from __future__ import annotations

import time
import unittest
from unittest.mock import patch

from app.common.types import CaseContext
from app.core.context_store import CaseContextStore


class CaseContextStoreTests(unittest.TestCase):
    """Tests for TTL-based eviction of supervisor case contexts."""

    def _make_store(self, *, ttl_seconds: float = 60.0) -> object:
        return CaseContextStore(ttl_seconds=ttl_seconds)

    def test_get_returns_none_for_unknown_key(self) -> None:
        store = self._make_store()
        self.assertIsNone(store.get("unknown-id"))

    def test_set_and_get_roundtrip(self) -> None:
        store = self._make_store()
        ctx = CaseContext(fields={"company_code": "1000"})
        store.set("ctx-1", ctx)
        self.assertEqual(store.get("ctx-1"), ctx)

    def test_set_overwrites_existing(self) -> None:
        store = self._make_store()
        store.set("ctx-1", CaseContext(fields={"a": "1"}))
        updated = CaseContext(fields={"a": "2"})
        store.set("ctx-1", updated)
        self.assertEqual(store.get("ctx-1"), updated)

    def test_get_refreshes_timestamp(self) -> None:
        base = time.monotonic()
        with patch("app.core.context_store.time.monotonic") as mock_time:
            mock_time.return_value = base
            store = self._make_store(ttl_seconds=1.0)
            store.set("ctx-1", CaseContext(fields={"a": "1"}))

            mock_time.return_value = base + 0.8
            self.assertIsNotNone(store.get("ctx-1"))

            mock_time.return_value = base + 1.6
            self.assertIsNotNone(store.get("ctx-1"))

    def test_expired_entry_returns_none(self) -> None:
        store = self._make_store(ttl_seconds=0.0)
        store.set("ctx-1", CaseContext(fields={"a": "1"}))
        self.assertIsNone(store.get("ctx-1"))

    def test_evict_removes_expired_entries(self) -> None:
        store = self._make_store(ttl_seconds=0.0)
        store.set("ctx-1", CaseContext(fields={"a": "1"}))
        store.set("ctx-2", CaseContext(fields={"b": "2"}))
        evicted = store.evict()
        self.assertEqual(evicted, 2)
        self.assertIsNone(store.get("ctx-1"))
        self.assertIsNone(store.get("ctx-2"))

    def test_evict_keeps_fresh_entries(self) -> None:
        store = self._make_store(ttl_seconds=300.0)
        ctx = CaseContext(fields={"a": "1"})
        store.set("ctx-1", ctx)
        evicted = store.evict()
        self.assertEqual(evicted, 0)
        self.assertEqual(store.get("ctx-1"), ctx)

    def test_evict_mixed_expired_and_fresh(self) -> None:
        base = time.monotonic()
        with patch("app.core.context_store.time.monotonic") as mock_time:
            mock_time.return_value = base
            store = self._make_store(ttl_seconds=10.0)
            store.set("stale-id", CaseContext(fields={"stale": "yes"}))

            mock_time.return_value = base + 15.0
            fresh = CaseContext(fields={"fresh": "yes"})
            store.set("fresh-id", fresh)

            mock_time.return_value = base + 20.0
            evicted = store.evict()

        self.assertEqual(evicted, 1)
        self.assertIsNone(store.get("stale-id"))
        self.assertIsNotNone(store.get("fresh-id"))

    def test_len_reflects_live_entries(self) -> None:
        store = self._make_store(ttl_seconds=300.0)
        self.assertEqual(len(store), 0)
        store.set("a", CaseContext())
        store.set("b", CaseContext())
        self.assertEqual(len(store), 2)

    def test_evict_logged(self) -> None:
        store = self._make_store(ttl_seconds=0.0)
        store.set("ctx-1", CaseContext())
        with self.assertLogs("app.core.context_store", level="INFO") as cm:
            store.evict()
        self.assertTrue(any("context_store.evicted" in msg for msg in cm.output))


if __name__ == "__main__":
    unittest.main()
