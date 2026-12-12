from __future__ import annotations

import asyncio
import time

from app.ratelimit import RequestGate


def test_batch_rest_window() -> None:
    async def run() -> tuple[float, dict]:
        gate = RequestGate(max_concurrency=2, batch_size=2, cooldown_seconds=0.05)
        started = time.monotonic()
        for _ in range(5):
            async with gate.slot():
                pass
        return time.monotonic() - started, gate.snapshot()

    elapsed, snapshot = asyncio.run(run())
    assert elapsed >= 0.1
    assert snapshot["total_started"] == 5
    assert snapshot["batch_size"] == 2
    assert snapshot["cooldown_seconds"] == 0.05


def test_concurrency_cap() -> None:
    async def run() -> int:
        gate = RequestGate(max_concurrency=2, batch_size=100, cooldown_seconds=0)
        current = 0
        peak = 0
        lock = asyncio.Lock()

        async def worker() -> None:
            nonlocal current, peak
            async with gate.slot():
                async with lock:
                    current += 1
                    peak = max(peak, current)
                await asyncio.sleep(0.02)
                async with lock:
                    current -= 1

        await asyncio.gather(*(worker() for _ in range(6)))
        return peak

    assert asyncio.run(run()) <= 2


def test_rejects_concurrency_above_hard_limit() -> None:
    try:
        RequestGate(max_concurrency=21)
    except ValueError as exc:
        assert "20" in str(exc)
    else:
        raise AssertionError("expected ValueError")
