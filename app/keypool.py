"""Multi-key pool: least-used rotation, 429 cooldown, auth/server failure marking.

The pool is intentionally synchronous and lives on the FastAPI event loop. A
single worker is assumed (see SPEC §4.3); if the app is ever run with multiple
workers, wrap acquire/release with a process-wide lock or move the pool to a
shared store.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

COOLDOWN_BASE_SECONDS = 60.0
COOLDOWN_MAX_SECONDS = 15 * 60.0
FAILURE_MARK_THRESHOLD = 3
SERVER_ERROR_COOLDOWN_SECONDS = 30.0


class NoAvailableKeyError(Exception):
    """All keys are cooling down or marked broken."""

    def __init__(self, retry_after: float) -> None:
        self.retry_after = max(0.0, retry_after)
        super().__init__(f"所有 API Key 均在冷却中，最快 {self.retry_after:.0f} 秒后恢复")


@dataclass
class ApiKeyState:
    key_id: str
    value: str
    in_use: int = 0
    total_used: int = 0
    cooldown_until: float = 0.0
    consecutive_failures: int = 0
    marked_broken: bool = False

    @property
    def available(self) -> bool:
        return not self.marked_broken and time.monotonic() >= self.cooldown_until

    def masked(self) -> str:
        value = self.value
        if len(value) <= 8:
            return "*" * len(value)
        return f"{value[:4]}...{value[-4:]}"

    def snapshot(self) -> dict:
        return {
            "key_id": self.key_id,
            "masked": self.masked(),
            "in_use": self.in_use,
            "total_used": self.total_used,
            "available": self.available,
            "cooldown_remaining": round(max(0.0, self.cooldown_until - time.monotonic()), 1),
            "consecutive_failures": self.consecutive_failures,
            "marked_broken": self.marked_broken,
        }


class KeyPool:
    """A pool for one provider. Selects the least-used available key."""

    def __init__(self, provider_name: str, keys: list[str]) -> None:
        cleaned = [k.strip() for k in keys if k and k.strip()]
        if not cleaned:
            raise ValueError(f"provider {provider_name} 的 Key 列表为空")
        self.provider_name = provider_name
        self._keys: list[ApiKeyState] = [
            ApiKeyState(key_id=f"{provider_name}#key{i + 1}", value=k)
            for i, k in enumerate(cleaned)
        ]
        self._cursor = 0

    def __len__(self) -> int:
        return len(self._keys)

    def acquire(self) -> ApiKeyState:
        candidates = [k for k in self._keys if k.available]
        if not candidates:
            soonest = min(k.cooldown_until for k in self._keys)
            raise NoAvailableKeyError(soonest - time.monotonic())
        min_use = min(k.in_use for k in candidates)
        tied = [k for k in candidates if k.in_use == min_use]
        self._cursor = (self._cursor + 1) % len(tied)
        chosen = tied[self._cursor]
        chosen.in_use += 1
        chosen.total_used += 1
        return chosen

    def release(self, key: ApiKeyState) -> None:
        key.in_use = max(0, key.in_use - 1)

    def report_success(self, key: ApiKeyState) -> None:
        key.consecutive_failures = 0
        key.marked_broken = False
        key.cooldown_until = 0.0

    def report_rate_limited(self, key: ApiKeyState) -> None:
        wait = min(
            COOLDOWN_MAX_SECONDS,
            COOLDOWN_BASE_SECONDS * (2 ** min(key.consecutive_failures, 4)),
        )
        key.cooldown_until = time.monotonic() + wait
        key.consecutive_failures += 1
        self._maybe_mark_broken(key)

    def report_auth_error(self, key: ApiKeyState) -> None:
        """401/403: the key itself is invalid or the account is restricted."""
        key.consecutive_failures += 1
        key.marked_broken = True
        key.cooldown_until = time.monotonic() + COOLDOWN_MAX_SECONDS

    def report_server_error(self, key: ApiKeyState) -> None:
        """5xx/network: short cooldown; repeated failures mark the key broken."""
        key.consecutive_failures += 1
        wait = min(COOLDOWN_MAX_SECONDS, SERVER_ERROR_COOLDOWN_SECONDS * key.consecutive_failures)
        key.cooldown_until = max(key.cooldown_until, time.monotonic() + wait)
        self._maybe_mark_broken(key)

    def _maybe_mark_broken(self, key: ApiKeyState) -> None:
        if key.consecutive_failures >= FAILURE_MARK_THRESHOLD:
            key.marked_broken = True
            key.cooldown_until = time.monotonic() + COOLDOWN_MAX_SECONDS

    def snapshot(self) -> list[dict]:
        return [k.snapshot() for k in self._keys]

    def reset_all(self) -> int:
        count = 0
        for key in self._keys:
            key.cooldown_until = 0.0
            key.consecutive_failures = 0
            key.marked_broken = False
            count += 1
        return count


class KeyPoolRegistry:
    """Name → KeyPool mapping, rebuilt when settings change."""

    def __init__(self, pools: dict[str, KeyPool] | None = None) -> None:
        self._pools = pools or {}

    def rebuild(self, providers: list[object]) -> None:
        pools: dict[str, KeyPool] = {}
        for provider in providers:
            name = getattr(provider, "name", "")
            keys = getattr(provider, "api_keys", [])
            if name and keys:
                try:
                    pools[name] = KeyPool(name, keys)
                except ValueError:
                    continue
        self._pools = pools

    def get(self, name: str) -> KeyPool | None:
        return self._pools.get(name)

    def first(self) -> KeyPool | None:
        return next(iter(self._pools.values()), None)

    def snapshot(self) -> dict[str, list[dict]]:
        return {name: pool.snapshot() for name, pool in self._pools.items()}

    def reset_all(self) -> int:
        return sum(pool.reset_all() for pool in self._pools.values())
