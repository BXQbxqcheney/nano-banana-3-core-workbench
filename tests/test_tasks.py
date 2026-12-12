from __future__ import annotations

import time

import pytest

from app.tasks import TaskLimitError, TaskRegistry


def test_task_lifecycle_and_events() -> None:
    registry = TaskRegistry(max_running=1, ttl_seconds=60)
    task = registry.create("edit", "prompt", {"mode": "hard"})
    registry.mark_running(task)
    registry.set_stage(task, "segment", 0.4, "分割中")
    registry.emit(task, "artifact", {"name": "layer_0.png"})

    queue = registry.subscribe(task, last_event_id=0)
    first = queue.get_nowait()
    assert first.event == "stage"
    assert first.data["stage"] == "segment"

    registry.finish(task, "done", outputs=[{"name": "out.png"}])
    assert task.status == "done"
    assert task.terminal is True
    assert task.outputs[0]["name"] == "out.png"
    assert task.public_view()["status"] == "done"


def test_task_limit() -> None:
    registry = TaskRegistry(max_running=1)
    registry.create("edit", "a", {})
    with pytest.raises(TaskLimitError):
        registry.create("edit", "b", {})


def test_cancel_queued_task() -> None:
    registry = TaskRegistry(max_running=2)
    task = registry.create("edit", "a", {})
    assert registry.request_cancel(task) is True
    assert task.status == "cancelled"
    assert registry.is_cancelled(task) is True


def test_cleanup_expired() -> None:
    registry = TaskRegistry(max_running=2, ttl_seconds=1)
    task = registry.create("edit", "a", {})
    task.finished_at = time.time() - 10
    task.status = "done"
    assert registry.cleanup_expired() == 1
    assert registry.get(task.id) is None
