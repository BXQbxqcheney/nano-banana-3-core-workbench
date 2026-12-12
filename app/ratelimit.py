"""Global provider request gate: concurrency cap + periodic rest window.

Rules (user-confirmed):
- At most 20 provider requests in flight at once.
- After every 20 requests, pause for 60 seconds before starting the next batch.
- Keys are rotated fairly by KeyPool (least-used + cursor), not by this gate.
"""

from __future__ import annotations

import asyncio
import time
from contextlib import asynccontextmanager
from typing import AsyncIterator

MAX_HARD_CONCURRENCY = 20


class RequestGate:
    def __init__(
        self,
        max_concurrency: int = 20,
        batch_size: int = 20,
        cooldown_seconds: int = 60,
    ) -> None:
        if max_concurrency < 1 or max_concurrency > MAX_HARD_CONCURRENCY:
            raise ValueError(f"max_concurrency must be 1..{MAX_HARD_CONCURRENCY}")
        if batch_size < 1:
            raise ValueError("batch_size must be >= 1")
        self.max_concurrency = max_concurrency
        self.batch_size = batch_size
        self.cooldown_seconds = max(0, cooldown_seconds)
        self._semaphore = asyncio.Semaphore(max_concurrency)
        self._lock = asyncio.Lock()
        self._count = 0
        self._cooldown_until = 0.0
        self._total_started = 0
        self._total_waited_seconds = 0.0

    async def _acquire_slot(self) -> None:
        await self._semaphore.acquire()
        try:
            while True:
                async with self._lock:
                    now = time.monotonic()
                    if now < self._cooldown_until:
                        wait = self._cooldown_until - now
                    elif self._count < self.batch_size:
                        self._count += 1
                        self._total_started += 1
                        return
                    else:
                        self._cooldown_until = now + self.cooldown_seconds
                        self._count = 0
                        wait = self.cooldown_seconds
                if wait > 0:
                    self._total_waited_seconds += wait
                    await asyncio.sleep(wait)
        except BaseException:
            self._semaphore.release()
            raise

    @asynccontextmanager
    async def slot(self) -> AsyncIterator[None]:
        """Context manager: wait for a slot, run the request, release the slot."""
        await self._acquire_slot()
        try:
            yield
        finally:
            self._semaphore.release()

    def snapshot(self) -> dict:
        now = time.monotonic()
        return {
            "max_concurrency": self.max_concurrency,
            "batch_size": self.batch_size,
            "cooldown_seconds": self.cooldown_seconds,
            "started_in_batch": self._count,
            "cooldown_remaining": round(max(0.0, self._cooldown_until - now), 1),
            "total_started": self._total_started,
            "total_waited_seconds": round(self._total_waited_seconds, 1),
        }
