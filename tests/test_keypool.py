from __future__ import annotations

import pytest

from app.keypool import KeyPool, NoAvailableKeyError


def test_least_used_is_fair() -> None:
    pool = KeyPool("p", [f"sk-test-{i}" for i in range(10)])
    for _ in range(100):
        key = pool.acquire()
        pool.release(key)
        pool.report_success(key)
    counts = [item["total_used"] for item in pool.snapshot()]
    assert len(set(counts)) == 1
    assert counts[0] == 10


def test_rate_limit_cooldown_and_reset() -> None:
    pool = KeyPool("p", ["sk-test-a", "sk-test-b"])
    key = pool.acquire()
    pool.release(key)
    pool.report_rate_limited(key)
    assert key.available is False
    snapshot = {item["key_id"]: item for item in pool.snapshot()}
    assert snapshot[key.key_id]["available"] is False
    assert snapshot[key.key_id]["cooldown_remaining"] > 0
    assert pool.reset_all() == 2
    assert key.available is True


def test_auth_error_marks_broken_and_exhausts() -> None:
    pool = KeyPool("p", ["sk-test-only"])
    key = pool.acquire()
    pool.release(key)
    pool.report_auth_error(key)
    assert key.marked_broken is True
    with pytest.raises(NoAvailableKeyError):
        pool.acquire()


def test_masked_never_leaks_full_key() -> None:
    pool = KeyPool("p", ["sk-abcdefghijklmnopqrstuvwxyz"])
    snapshot = pool.snapshot()[0]
    assert "abcdefghijklmnopqrstuvwxyz" not in snapshot["masked"]
    assert snapshot["masked"].startswith("sk-a")
