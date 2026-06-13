from __future__ import annotations

import copy
import time
from dataclasses import dataclass


@dataclass(frozen=True)
class CachedSession:
    session_id: str
    data: dict[str, object]
    cached_at: float


class SessionCache:
    """In-process session cache with TTL-based expiry."""

    def __init__(self, ttl_seconds: float = 60.0) -> None:
        self._entries: dict[str, CachedSession] = {}
        self._ttl = ttl_seconds

    def get(self, session_id: str) -> dict[str, object] | None:
        entry = self._entries.get(session_id)
        if entry is None:
            return None
        if time.monotonic() - entry.cached_at > self._ttl:
            del self._entries[session_id]
            return None
        return dict(entry.data)

    def put(self, session_id: str, data: dict[str, object]) -> None:
        self._entries[session_id] = CachedSession(
            session_id=session_id,
            data=copy.deepcopy(data),
            cached_at=time.monotonic(),
        )

    def invalidate(self, session_id: str) -> None:
        self._entries.pop(session_id, None)

    def clear(self) -> None:
        self._entries.clear()
