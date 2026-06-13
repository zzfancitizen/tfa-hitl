from __future__ import annotations

import logging
import math
import os
import threading
import time

from app.common.types import CaseContext

logger = logging.getLogger(__name__)

_DEFAULT_CONTEXT_TTL_SECONDS: float = 1200.0
_DEFAULT_MAX_ENTRIES: int = 10_000


def _resolve_context_ttl() -> float:
    raw = os.environ.get("CONTEXT_TTL_SECONDS")
    if raw is None:
        return _DEFAULT_CONTEXT_TTL_SECONDS
    try:
        value = float(raw)
    except (ValueError, TypeError):
        logger.warning(
            "context_store.ttl_env_invalid",
            extra={"env_value": raw},
        )
        return _DEFAULT_CONTEXT_TTL_SECONDS
    if value <= 0 or not math.isfinite(value):
        logger.warning(
            "context_store.ttl_out_of_range",
            extra={"env_value": raw, "using_default": _DEFAULT_CONTEXT_TTL_SECONDS},
        )
        return _DEFAULT_CONTEXT_TTL_SECONDS
    return value


_CONTEXT_TTL_SECONDS: float = _resolve_context_ttl()


class CaseContextStore:
    """TTL-based store for CaseContext instances.

    Each entry records a monotonic timestamp on set/get.
    Entries older than ttl_seconds are considered expired.
    Call evict() periodically to purge expired entries.

    A ``max_entries`` cap prevents unbounded memory growth.
    All mutations are guarded by a threading lock to avoid
    race conditions under concurrent access.
    """

    def __init__(
        self,
        *,
        ttl_seconds: float = _CONTEXT_TTL_SECONDS,
        max_entries: int = _DEFAULT_MAX_ENTRIES,
    ) -> None:
        self._entries: dict[str, tuple[CaseContext, float]] = {}
        self._ttl = ttl_seconds
        self._max_entries = max_entries
        self._lock = threading.Lock()

    def get(self, context_id: str) -> CaseContext | None:
        with self._lock:
            entry = self._entries.get(context_id)
            if entry is None:
                return None
            ctx, ts = entry
            if time.monotonic() - ts > self._ttl:
                del self._entries[context_id]
                return None
            self._entries[context_id] = (ctx, time.monotonic())
            return ctx

    def set(self, context_id: str, ctx: CaseContext) -> None:
        with self._lock:
            if (
                context_id not in self._entries
                and len(self._entries) >= self._max_entries
            ):
                self._evict_unlocked()
                if len(self._entries) >= self._max_entries:
                    self._evict_oldest_unlocked()
            self._entries[context_id] = (ctx, time.monotonic())

    def evict(self) -> int:
        with self._lock:
            return self._evict_unlocked()

    def _evict_unlocked(self) -> int:
        """Evict expired entries. Caller must hold ``self._lock``."""
        now = time.monotonic()
        expired = [
            cid for cid, (_, ts) in self._entries.items() if now - ts > self._ttl
        ]
        for cid in expired:
            del self._entries[cid]
        if expired:
            logger.info(
                "context_store.evicted",
                extra={"evicted_count": len(expired), "remaining": len(self._entries)},
            )
        return len(expired)

    def _evict_oldest_unlocked(self) -> None:
        """Evict the oldest entry by timestamp to make room. Caller must hold ``self._lock``."""
        if not self._entries:
            return
        oldest_cid = min(self._entries, key=lambda cid: self._entries[cid][1])
        del self._entries[oldest_cid]
        logger.warning(
            "context_store.capacity_evicted",
            extra={
                "evicted_context_id": oldest_cid,
                "max_entries": self._max_entries,
                "remaining": len(self._entries),
            },
        )

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)
