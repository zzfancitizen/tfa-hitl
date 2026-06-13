from __future__ import annotations

import logging
import math
import os
import threading
from datetime import datetime, timezone

from langgraph.checkpoint.memory import MemorySaver

from app.core.observability import track_operation_sync  # noqa: E402


logger = logging.getLogger(__name__)

_DEFAULT_CHECKPOINT_TTL_SECONDS: float = 1200.0


def _resolve_ttl(explicit: float | None) -> float:
    if explicit is not None:
        if explicit <= 0 or not math.isfinite(explicit):
            raise ValueError(
                f"ttl_seconds must be a positive finite number, got {explicit}"
            )
        return explicit
    env_value = os.environ.get("CHECKPOINT_TTL_SECONDS")
    if env_value is not None:
        try:
            value = float(env_value)
        except ValueError:
            logger.warning(
                "checkpoint.ttl_env_invalid",
                extra={"env_value": env_value},
            )
            return _DEFAULT_CHECKPOINT_TTL_SECONDS
        if value <= 0 or not math.isfinite(value):
            logger.warning(
                "checkpoint.ttl_out_of_range",
                extra={
                    "env_value": env_value,
                    "using_default": _DEFAULT_CHECKPOINT_TTL_SECONDS,
                },
            )
            return _DEFAULT_CHECKPOINT_TTL_SECONDS
        return value
    return _DEFAULT_CHECKPOINT_TTL_SECONDS


def _referenced_blob_keys(
    thread_id: str,
    checkpoint_ns: str,
    channel_versions: dict[str, str | int | float],
) -> set[tuple[str, str, str, str | int | float]]:
    return {
        (thread_id, checkpoint_ns, channel, version)
        for channel, version in channel_versions.items()
    }


_DEFAULT_MAX_THREADS: int = 10_000


class CheckpointEviction:
    """TTL-based eviction for MemorySaver checkpoints.

    Prunes checkpoints older than ttl_seconds while always preserving
    the latest checkpoint per thread (safety net).
    Cleans associated writes and orphaned blobs.

    A ``max_threads`` cap prevents unbounded memory growth: when the
    number of distinct thread_ids exceeds the cap, the oldest threads
    (by latest checkpoint timestamp) are removed entirely.
    """

    def __init__(
        self,
        checkpointer: MemorySaver,
        *,
        ttl_seconds: float | None = None,
        max_threads: int = _DEFAULT_MAX_THREADS,
    ) -> None:
        self._checkpointer = checkpointer
        self._ttl = _resolve_ttl(ttl_seconds)
        self._max_threads = max_threads
        self._lock = threading.Lock()

    def evict(self) -> int:
        with track_operation_sync("checkpoint_eviction"):
            return self._evict_inner()

    def _evict_inner(self) -> int:
        cutoff = datetime.now(timezone.utc).timestamp() - self._ttl
        total_pruned = 0
        orphaned_blob_keys: set[tuple[str, str, str, str | int | float]] = set()
        surviving_blob_keys: set[tuple[str, str, str, str | int | float]] = set()
        blobs_freed = 0
        thread_count = 0

        with self._lock:
            thread_ids = list(self._checkpointer.storage.keys())
            for thread_id in thread_ids:
                try:
                    ns_dict = self._checkpointer.storage[thread_id]
                except KeyError:
                    continue
                for checkpoint_ns in list(ns_dict.keys()):
                    checkpoints = ns_dict[checkpoint_ns]
                    if not checkpoints:
                        continue

                    sorted_ids = sorted(checkpoints.keys(), reverse=True)

                    for cp_id in sorted_ids:
                        cp_data = checkpoints[cp_id][0]
                        cp = self._checkpointer.serde.loads_typed(cp_data)
                        if not isinstance(cp, dict):
                            continue
                        channel_versions = cp.get("channel_versions", {})
                        blob_keys = _referenced_blob_keys(
                            thread_id, checkpoint_ns, channel_versions
                        )

                        if cp_id == sorted_ids[0]:
                            surviving_blob_keys.update(blob_keys)
                            continue

                        ts_str = cp.get("ts", "")
                        if not ts_str:
                            surviving_blob_keys.update(blob_keys)
                            continue
                        cp_ts = datetime.fromisoformat(ts_str).timestamp()
                        if cp_ts < cutoff:
                            orphaned_blob_keys.update(blob_keys)
                            del checkpoints[cp_id]
                            writes_key = (thread_id, checkpoint_ns, cp_id)
                            if writes_key in self._checkpointer.writes:
                                del self._checkpointer.writes[writes_key]
                            total_pruned += 1
                        else:
                            surviving_blob_keys.update(blob_keys)

            blobs_to_delete = orphaned_blob_keys - surviving_blob_keys
            for blob_key in blobs_to_delete:
                if blob_key in self._checkpointer.blobs:
                    del self._checkpointer.blobs[blob_key]

            # Cap-based eviction: remove oldest threads when count exceeds max
            remaining_thread_ids = list(self._checkpointer.storage.keys())
            overflow = len(remaining_thread_ids) - self._max_threads
            if overflow > 0:
                threads_removed = self._evict_oldest_threads(
                    remaining_thread_ids, overflow, surviving_blob_keys
                )
                total_pruned += threads_removed

            blobs_freed = len(blobs_to_delete)
            thread_count = len(self._checkpointer.storage)

        if total_pruned > 0:
            logger.info(
                "checkpoint.evicted",
                extra={
                    "pruned_count": total_pruned,
                    "blobs_freed": blobs_freed,
                    "thread_count": thread_count,
                },
            )

        return total_pruned

    def _evict_oldest_threads(
        self,
        thread_ids: list[str],
        count: int,
        surviving_blob_keys: set[tuple[str, str, str, str | int | float]],
    ) -> int:
        """Remove entire threads by oldest latest-checkpoint timestamp.

        Caller must hold ``self._lock``. Cleans up associated writes and
        orphaned blobs.
        """
        thread_latest_ts: list[tuple[str, float]] = []
        for tid in thread_ids:
            ns_dict = self._checkpointer.storage.get(tid)
            if not ns_dict:
                continue
            latest_ts = 0.0
            for checkpoint_ns in ns_dict.values():
                for cp_id in checkpoint_ns:
                    try:
                        cp_data = checkpoint_ns[cp_id][0]
                        cp = self._checkpointer.serde.loads_typed(cp_data)
                        if isinstance(cp, dict) and cp.get("ts"):
                            cp_ts = datetime.fromisoformat(cp["ts"]).timestamp()
                            latest_ts = max(latest_ts, cp_ts)
                    except Exception:
                        logger.debug(
                            "checkpoint.ts_parse_error",
                            extra={"thread_id": tid},
                            exc_info=True,
                        )
                        continue
            thread_latest_ts.append((tid, latest_ts))

        thread_latest_ts.sort(key=lambda t: t[1])
        threads_to_remove = thread_latest_ts[:count]
        removed = 0
        evicted_blob_keys: set[tuple[str, str, str, str | int | float]] = set()
        for tid, _ in threads_to_remove:
            ns_dict = self._checkpointer.storage.pop(tid, None)
            if ns_dict is None:
                continue
            for checkpoint_ns_name, checkpoints in ns_dict.items():
                for cp_id in list(checkpoints.keys()):
                    try:
                        cp_data = checkpoints[cp_id][0]
                        cp = self._checkpointer.serde.loads_typed(cp_data)
                        if isinstance(cp, dict):
                            channel_versions = cp.get("channel_versions", {})
                            evicted_blob_keys.update(
                                _referenced_blob_keys(
                                    tid, checkpoint_ns_name, channel_versions
                                )
                            )
                    except (KeyError, ValueError, TypeError) as exc:
                        logger.debug(
                            "checkpoint.blob_cleanup_error",
                            extra={"error": str(exc)},
                        )
                    writes_key = (tid, checkpoint_ns_name, cp_id)
                    if writes_key in self._checkpointer.writes:
                        del self._checkpointer.writes[writes_key]
                    removed += 1

        # Remove blobs not referenced by any surviving thread
        orphaned = evicted_blob_keys - surviving_blob_keys
        for blob_key in orphaned:
            if blob_key in self._checkpointer.blobs:
                del self._checkpointer.blobs[blob_key]

        if threads_to_remove:
            logger.warning(
                "checkpoint.capacity_evicted",
                extra={
                    "threads_removed": len(threads_to_remove),
                    "checkpoints_removed": removed,
                    "blobs_freed": len(orphaned),
                    "max_threads": self._max_threads,
                },
            )
        return removed
