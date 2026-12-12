"""In-memory task registry: state machine, event history, SSE fan-out, TTL cleanup.

Task states: queued -> running -> done | failed | cancelled.
Each task keeps a bounded event history for polling fallback and Last-Event-ID
replay. SSE subscribers each get an asyncio.Queue.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

MAX_EVENT_HISTORY = 500


class TaskLimitError(Exception):
    """Too many queued/running tasks."""


@dataclass
class Event:
    seq: int
    ts: float
    event: str  # stage | log | artifact | done | error
    data: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"seq": self.seq, "ts": self.ts, "event": self.event, "data": self.data}


@dataclass
class Task:
    id: str
    type: str
    prompt: str
    params: dict[str, Any]
    status: str = "queued"
    stage: str = ""
    progress: float = 0.0
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    finished_at: float | None = None
    outputs: list[dict[str, Any]] = field(default_factory=list)
    events: list[Event] = field(default_factory=list)
    error: dict[str, Any] | None = None
    cancel_requested: bool = False
    next_seq: int = 1
    _queues: list[asyncio.Queue] = field(default_factory=list, repr=False)

    @property
    def terminal(self) -> bool:
        return self.status in ("done", "failed", "cancelled")

    def public_view(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": self.type,
            "status": self.status,
            "stage": self.stage,
            "progress": round(self.progress, 4),
            "prompt": self.prompt,
            "params": self.params,
            "outputs": self.outputs,
            "events": [event.to_dict() for event in self.events],
            "error": self.error,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "finished_at": self.finished_at,
        }


class TaskRegistry:
    def __init__(self, max_running: int = 4, ttl_seconds: int = 86400) -> None:
        self._tasks: dict[str, Task] = {}
        self._max_running = max(1, int(max_running))
        self._ttl = max(1, int(ttl_seconds))

    def create(self, task_type: str, prompt: str, params: dict[str, Any]) -> Task:
        active = sum(1 for task in self._tasks.values() if task.status in ("queued", "running"))
        if active >= self._max_running:
            raise TaskLimitError(f"运行中任务已达上限 {self._max_running}，请稍后再试")
        task = Task(id=uuid.uuid4().hex[:12], type=task_type, prompt=prompt, params=params)
        self._tasks[task.id] = task
        return task

    def get(self, task_id: str) -> Task | None:
        return self._tasks.get(task_id)

    def mark_running(self, task: Task) -> None:
        task.status = "running"
        task.updated_at = time.time()

    def set_stage(self, task: Task, stage: str, progress: float | None = None, message: str = "") -> None:
        task.stage = stage
        if progress is not None:
            task.progress = max(0.0, min(1.0, float(progress)))
        task.updated_at = time.time()
        self.emit(task, "stage", {"stage": stage, "progress": task.progress, "message": message})

    def emit(self, task: Task, event: str, data: dict[str, Any] | None = None) -> None:
        item = Event(seq=task.next_seq, ts=time.time(), event=event, data=data or {})
        task.next_seq += 1
        task.events.append(item)
        if len(task.events) > MAX_EVENT_HISTORY:
            del task.events[: len(task.events) - MAX_EVENT_HISTORY]
        task.updated_at = time.time()
        for queue in list(task._queues):
            try:
                queue.put_nowait(item)
            except asyncio.QueueFull:
                try:
                    queue.get_nowait()
                    queue.put_nowait(item)
                except (asyncio.QueueEmpty, asyncio.QueueFull):
                    pass

    def subscribe(self, task: Task, last_event_id: int = 0) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=1000)
        for event in task.events:
            if event.seq > last_event_id:
                queue.put_nowait(event)
        task._queues.append(queue)
        return queue

    def unsubscribe(self, task: Task, queue: asyncio.Queue) -> None:
        if queue in task._queues:
            task._queues.remove(queue)

    def finish(
        self,
        task: Task,
        status: str,
        outputs: list[dict[str, Any]] | None = None,
        error: dict[str, Any] | None = None,
    ) -> None:
        task.status = status
        task.finished_at = time.time()
        task.updated_at = task.finished_at
        task.progress = 1.0 if status == "done" else task.progress
        if outputs is not None:
            task.outputs = outputs
        if error is not None:
            task.error = error
            self.emit(task, "error", {"code": error.get("code", "internal_error"), "message": error.get("message", "")})
        else:
            self.emit(task, "done", {"status": status})

    def request_cancel(self, task: Task) -> bool:
        task.cancel_requested = True
        if task.status == "queued":
            self.finish(task, "cancelled")
            return True
        return False

    def is_cancelled(self, task: Task) -> bool:
        return task.cancel_requested or task.status == "cancelled"

    def cleanup_expired(self) -> int:
        now = time.time()
        expired = [
            task_id
            for task_id, task in self._tasks.items()
            if task.terminal and task.finished_at is not None and now - task.finished_at > self._ttl
        ]
        for task_id in expired:
            del self._tasks[task_id]
        return len(expired)

    def stats(self) -> dict[str, Any]:
        by_status: dict[str, int] = {}
        for task in self._tasks.values():
            by_status[task.status] = by_status.get(task.status, 0) + 1
        return {"total": len(self._tasks), "by_status": by_status}
