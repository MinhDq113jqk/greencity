"""Thread-safe, strictly scope-keyed short-TTL cache for read-only summary endpoints."""

from __future__ import annotations

import threading
import time
from typing import Any

from app.core.policy import UserContext


class ScopedSummaryCache:
    def __init__(self, max_entries: int = 512) -> None:
        self._max_entries = max_entries
        self._lock = threading.Lock()
        self._store: dict[tuple[Any, ...], tuple[float, Any]] = {}

    def get(self, key: tuple[Any, ...]) -> Any | None:
        now = time.monotonic()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            expires_at, value = entry
            if expires_at <= now:
                self._store.pop(key, None)
                return None
            return value

    def set(self, key: tuple[Any, ...], value: Any, ttl_seconds: float) -> None:
        if ttl_seconds <= 0:
            return
        now = time.monotonic()
        expires_at = now + ttl_seconds
        with self._lock:
            if len(self._store) >= self._max_entries:
                expired_keys = [k for k, (exp, _) in self._store.items() if exp <= now]
                for k in expired_keys:
                    self._store.pop(k, None)
                if len(self._store) >= self._max_entries:
                    self._store.pop(next(iter(self._store)), None)
            self._store[key] = (expires_at, value)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()


def user_scope_cache_prefix(context: UserContext) -> tuple[Any, ...]:
    grants = tuple(
        sorted(
            (g.role, str(g.building_id) if g.building_id else "")
            for g in context.role_grants
        )
    )
    return (context.tenant_id, context.active_site_id, context.account_id, grants)
