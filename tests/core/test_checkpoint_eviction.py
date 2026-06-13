from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from langgraph.checkpoint.memory import MemorySaver


def _make_checkpointer_with_data(
    thread_id: str = "thread-1",
    checkpoint_count: int = 3,
    *,
    start_time: datetime | None = None,
    interval_seconds: float = 60.0,
) -> MemorySaver:
    """Build a MemorySaver and populate it with fake checkpoints at known timestamps."""
    from langgraph.checkpoint.base.id import uuid6

    saver = MemorySaver()
    base = start_time or datetime.now(timezone.utc) - timedelta(
        seconds=interval_seconds * checkpoint_count
    )
    parent_id: str | None = None

    for i in range(checkpoint_count):
        ts = base + timedelta(seconds=interval_seconds * i)
        cp_id = str(uuid6(clock_seq=i))
        checkpoint = {
            "v": 1,
            "id": cp_id,
            "ts": ts.isoformat(),
            "channel_values": {},
            "channel_versions": {"messages": str(i)},
            "versions_seen": {},
            "pending_sends": [],
        }
        metadata = {"source": "input", "step": i, "parents": {}}
        new_versions = {}
        config = {
            "configurable": {
                "thread_id": thread_id,
                "checkpoint_ns": "",
                "checkpoint_id": parent_id,
            }
        }
        saver.put(config, checkpoint, metadata, new_versions)
        parent_id = cp_id

    return saver


class TestCheckpointEvictionRemovesOld(unittest.TestCase):
    """Old checkpoints beyond TTL are pruned."""

    def test_evict_removes_old_checkpoints(self) -> None:
        from app.core.checkpoint_eviction import CheckpointEviction

        start = datetime.now(timezone.utc) - timedelta(seconds=600)
        saver = _make_checkpointer_with_data(
            checkpoint_count=5,
            start_time=start,
            interval_seconds=120.0,
        )
        initial_count = sum(
            len(saver.storage[t][ns]) for t in saver.storage for ns in saver.storage[t]
        )
        self.assertEqual(initial_count, 5)

        eviction = CheckpointEviction(saver, ttl_seconds=300.0)
        pruned = eviction.evict()

        self.assertGreater(pruned, 0)
        remaining = sum(
            len(saver.storage[t][ns]) for t in saver.storage for ns in saver.storage[t]
        )
        self.assertLess(remaining, initial_count)


class TestCheckpointEvictionKeepsRecent(unittest.TestCase):
    """Checkpoints within TTL window are preserved."""

    def test_evict_keeps_recent_checkpoints(self) -> None:
        from app.core.checkpoint_eviction import CheckpointEviction

        start = datetime.now(timezone.utc) - timedelta(seconds=60)
        saver = _make_checkpointer_with_data(
            checkpoint_count=3,
            start_time=start,
            interval_seconds=20.0,
        )
        eviction = CheckpointEviction(saver, ttl_seconds=300.0)
        pruned = eviction.evict()

        self.assertEqual(pruned, 0)
        remaining = sum(
            len(saver.storage[t][ns]) for t in saver.storage for ns in saver.storage[t]
        )
        self.assertEqual(remaining, 3)


class TestCheckpointEvictionMixed(unittest.TestCase):
    """Thread has both old and recent checkpoints; only old ones pruned."""

    def test_evict_mixed_old_and_recent(self) -> None:
        from app.core.checkpoint_eviction import CheckpointEviction

        start = datetime.now(timezone.utc) - timedelta(seconds=500)
        saver = _make_checkpointer_with_data(
            checkpoint_count=5,
            start_time=start,
            interval_seconds=120.0,
        )
        eviction = CheckpointEviction(saver, ttl_seconds=300.0)
        pruned = eviction.evict()

        remaining = sum(
            len(saver.storage[t][ns]) for t in saver.storage for ns in saver.storage[t]
        )
        self.assertGreater(pruned, 0)
        self.assertGreater(remaining, 0)


class TestCheckpointEvictionCleansWrites(unittest.TestCase):
    """Associated writes entries for pruned checkpoints are removed."""

    def test_evict_cleans_writes(self) -> None:
        from app.core.checkpoint_eviction import CheckpointEviction

        start = datetime.now(timezone.utc) - timedelta(seconds=600)
        saver = _make_checkpointer_with_data(
            checkpoint_count=3,
            start_time=start,
            interval_seconds=120.0,
        )
        old_cp_ids = set()
        for ns_data in saver.storage["thread-1"].values():
            old_cp_ids.update(ns_data.keys())

        for cp_id in old_cp_ids:
            saver.writes[("thread-1", "", cp_id)] = {
                (f"task-{cp_id}", 0): (f"task-{cp_id}", "ch", ("json", b"{}"), "")
            }

        eviction = CheckpointEviction(saver, ttl_seconds=60.0)
        eviction.evict()

        surviving_cp_ids = set()
        for ns_data in saver.storage["thread-1"].values():
            surviving_cp_ids.update(ns_data.keys())

        for key in saver.writes:
            self.assertIn(
                key[2],
                surviving_cp_ids,
                f"Writes for pruned checkpoint {key[2]} should have been cleaned",
            )


class TestCheckpointEvictionReturnsCount(unittest.TestCase):
    """evict() returns the number of pruned checkpoints."""

    def test_returns_zero_when_nothing_expired(self) -> None:
        from app.core.checkpoint_eviction import CheckpointEviction

        start = datetime.now(timezone.utc) - timedelta(seconds=10)
        saver = _make_checkpointer_with_data(
            checkpoint_count=2, start_time=start, interval_seconds=3.0
        )
        eviction = CheckpointEviction(saver, ttl_seconds=300.0)
        self.assertEqual(eviction.evict(), 0)

    def test_returns_pruned_count(self) -> None:
        from app.core.checkpoint_eviction import CheckpointEviction

        start = datetime.now(timezone.utc) - timedelta(seconds=600)
        saver = _make_checkpointer_with_data(
            checkpoint_count=4,
            start_time=start,
            interval_seconds=120.0,
        )
        eviction = CheckpointEviction(saver, ttl_seconds=120.0)
        pruned = eviction.evict()
        self.assertGreater(pruned, 0)


class TestCheckpointEvictionPreservesLatest(unittest.TestCase):
    """Always keeps at least 1 checkpoint per thread, even if all are old."""

    def test_preserves_latest_when_all_expired(self) -> None:
        from app.core.checkpoint_eviction import CheckpointEviction

        start = datetime.now(timezone.utc) - timedelta(seconds=3600)
        saver = _make_checkpointer_with_data(
            checkpoint_count=4,
            start_time=start,
            interval_seconds=60.0,
        )
        eviction = CheckpointEviction(saver, ttl_seconds=60.0)
        eviction.evict()

        remaining = sum(
            len(saver.storage[t][ns]) for t in saver.storage for ns in saver.storage[t]
        )
        self.assertEqual(remaining, 1)


class TestCheckpointEvictionLogs(unittest.TestCase):
    """Logs when checkpoints are pruned, silent when nothing to prune."""

    def test_logs_when_pruned(self) -> None:
        from app.core.checkpoint_eviction import CheckpointEviction

        start = datetime.now(timezone.utc) - timedelta(seconds=3600)
        saver = _make_checkpointer_with_data(
            checkpoint_count=3, start_time=start, interval_seconds=60.0
        )
        eviction = CheckpointEviction(saver, ttl_seconds=60.0)
        with self.assertLogs("app.core.checkpoint_eviction", level="INFO") as cm:
            eviction.evict()
        self.assertTrue(any("checkpoint.evicted" in msg for msg in cm.output))

    def test_no_log_when_nothing_pruned(self) -> None:
        from app.core.checkpoint_eviction import CheckpointEviction

        start = datetime.now(timezone.utc) - timedelta(seconds=10)
        saver = _make_checkpointer_with_data(
            checkpoint_count=2, start_time=start, interval_seconds=3.0
        )
        eviction = CheckpointEviction(saver, ttl_seconds=300.0)
        with self.assertNoLogs("app.core.checkpoint_eviction", level="INFO"):
            eviction.evict()


class TestCheckpointEvictionConfig(unittest.TestCase):
    """TTL is configurable via constructor and env var."""

    def test_default_ttl(self) -> None:
        from app.core.checkpoint_eviction import (
            CheckpointEviction,
            _DEFAULT_CHECKPOINT_TTL_SECONDS,
        )

        saver = MemorySaver()
        eviction = CheckpointEviction(saver)
        self.assertEqual(eviction._ttl, _DEFAULT_CHECKPOINT_TTL_SECONDS)
        self.assertEqual(eviction._ttl, 1200.0)

    def test_ttl_from_env(self) -> None:
        from app.core.checkpoint_eviction import CheckpointEviction

        saver = MemorySaver()
        with patch.dict("os.environ", {"CHECKPOINT_TTL_SECONDS": "600"}):
            eviction = CheckpointEviction(saver)
        self.assertEqual(eviction._ttl, 600.0)

    def test_explicit_ttl_overrides_env(self) -> None:
        from app.core.checkpoint_eviction import CheckpointEviction

        saver = MemorySaver()
        with patch.dict("os.environ", {"CHECKPOINT_TTL_SECONDS": "600"}):
            eviction = CheckpointEviction(saver, ttl_seconds=300.0)
        self.assertEqual(eviction._ttl, 300.0)


class TestCheckpointEvictionMultipleThreads(unittest.TestCase):
    """Eviction works correctly across multiple threads."""

    def test_evict_across_threads(self) -> None:
        from app.core.checkpoint_eviction import CheckpointEviction

        old_start = datetime.now(timezone.utc) - timedelta(seconds=3600)
        recent_start = datetime.now(timezone.utc) - timedelta(seconds=30)

        saver = _make_checkpointer_with_data(
            thread_id="old-thread",
            checkpoint_count=3,
            start_time=old_start,
            interval_seconds=60.0,
        )
        recent_saver = _make_checkpointer_with_data(
            thread_id="recent-thread",
            checkpoint_count=3,
            start_time=recent_start,
            interval_seconds=5.0,
        )
        for tid in recent_saver.storage:
            saver.storage[tid] = recent_saver.storage[tid]
        for k, v in recent_saver.writes.items():
            saver.writes[k] = v
        saver.blobs.update(recent_saver.blobs)

        eviction = CheckpointEviction(saver, ttl_seconds=300.0)
        eviction.evict()

        old_remaining = sum(
            len(saver.storage["old-thread"][ns])
            for ns in saver.storage.get("old-thread", {})
        )
        recent_remaining = sum(
            len(saver.storage["recent-thread"][ns])
            for ns in saver.storage.get("recent-thread", {})
        )
        self.assertEqual(old_remaining, 1)
        self.assertEqual(recent_remaining, 3)


class TestCheckpointEvictionCleansBlobs(unittest.TestCase):
    """Orphaned blobs are freed when their checkpoint is evicted."""

    def test_evict_removes_orphaned_blobs(self) -> None:
        from app.core.checkpoint_eviction import CheckpointEviction

        start = datetime.now(timezone.utc) - timedelta(seconds=3600)
        saver = _make_checkpointer_with_data(
            checkpoint_count=3,
            start_time=start,
            interval_seconds=60.0,
        )
        for i in range(3):
            saver.blobs[("thread-1", "", "messages", str(i))] = (
                "msgpack",
                b"fake-blob-data",
            )

        eviction = CheckpointEviction(saver, ttl_seconds=60.0)
        eviction.evict()

        remaining_cp = sum(
            len(saver.storage[t][ns]) for t in saver.storage for ns in saver.storage[t]
        )
        self.assertEqual(remaining_cp, 1)

        surviving_cp_ids = set()
        for ns_data in saver.storage["thread-1"].values():
            surviving_cp_ids.update(ns_data.keys())

        surviving_versions: set[str] = set()
        for cp_id in surviving_cp_ids:
            cp_data = saver.storage["thread-1"][""][cp_id][0]
            cp = saver.serde.loads_typed(cp_data)
            surviving_versions.update(cp.get("channel_versions", {}).values())

        for blob_key in list(saver.blobs.keys()):
            if blob_key[0] == "thread-1":
                version = blob_key[3]
                self.assertIn(
                    version,
                    surviving_versions,
                    f"Blob with version {version} should have been freed",
                )

    def test_evict_keeps_blobs_referenced_by_surviving_checkpoint(self) -> None:
        from app.core.checkpoint_eviction import CheckpointEviction

        start = datetime.now(timezone.utc) - timedelta(seconds=30)
        saver = _make_checkpointer_with_data(
            checkpoint_count=2,
            start_time=start,
            interval_seconds=10.0,
        )
        for i in range(2):
            saver.blobs[("thread-1", "", "messages", str(i))] = (
                "msgpack",
                b"blob-data",
            )

        initial_blob_count = len(saver.blobs)
        eviction = CheckpointEviction(saver, ttl_seconds=300.0)
        eviction.evict()

        self.assertEqual(len(saver.blobs), initial_blob_count)


class TestCheckpointEvictionCorruptedData(unittest.TestCase):
    """Eviction handles corrupted checkpoint data gracefully."""

    def test_skips_non_dict_checkpoint(self) -> None:
        from app.core.checkpoint_eviction import CheckpointEviction

        start = datetime.now(timezone.utc) - timedelta(seconds=3600)
        saver = _make_checkpointer_with_data(
            checkpoint_count=3,
            start_time=start,
            interval_seconds=60.0,
        )

        cp_ids = sorted(saver.storage["thread-1"][""].keys())
        corrupted_id = cp_ids[0]
        _, meta, parent = saver.storage["thread-1"][""][corrupted_id]
        saver.storage["thread-1"][""][corrupted_id] = (
            saver.serde.dumps_typed(42),
            meta,
            parent,
        )

        eviction = CheckpointEviction(saver, ttl_seconds=60.0)
        pruned = eviction.evict()
        self.assertGreaterEqual(pruned, 0)


class TestCheckpointEvictionInvalidEnv(unittest.TestCase):
    """Invalid env var falls back to default TTL."""

    def test_invalid_env_falls_back_to_default(self) -> None:
        from app.core.checkpoint_eviction import (
            CheckpointEviction,
            _DEFAULT_CHECKPOINT_TTL_SECONDS,
        )

        saver = MemorySaver()
        with patch.dict("os.environ", {"CHECKPOINT_TTL_SECONDS": "not-a-number"}):
            eviction = CheckpointEviction(saver)
        self.assertEqual(eviction._ttl, _DEFAULT_CHECKPOINT_TTL_SECONDS)

    def test_invalid_env_logs_warning(self) -> None:
        from app.core.checkpoint_eviction import CheckpointEviction

        saver = MemorySaver()
        with self.assertLogs("app.core.checkpoint_eviction", level="WARNING"):
            with patch.dict("os.environ", {"CHECKPOINT_TTL_SECONDS": "abc"}):
                CheckpointEviction(saver)


class TestCheckpointEvictionConcurrentKeyError(unittest.TestCase):
    """Eviction handles thread deletion during iteration."""

    def test_skips_deleted_thread(self) -> None:
        from app.core.checkpoint_eviction import CheckpointEviction

        start = datetime.now(timezone.utc) - timedelta(seconds=3600)
        saver = _make_checkpointer_with_data(
            checkpoint_count=2,
            start_time=start,
            interval_seconds=60.0,
        )

        eviction = CheckpointEviction(saver, ttl_seconds=60.0)

        del saver.storage["thread-1"]

        pruned = eviction.evict()
        self.assertEqual(pruned, 0)


if __name__ == "__main__":
    unittest.main()
