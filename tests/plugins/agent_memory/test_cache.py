from __future__ import annotations

import time
from unittest.mock import patch

from app.plugins.agent_memory.cache import CachedSession, SessionCache


class TestCachedSession:
    def test_frozen_dataclass_is_immutable(self) -> None:
        entry = CachedSession(session_id="s1", data={"key": "val"}, cached_at=1.0)
        assert entry.session_id == "s1"
        try:
            entry.session_id = "s2"  # type: ignore[misc]
            assert False, "Should have raised"
        except AttributeError:
            pass


class TestSessionCache:
    def test_get_returns_none_on_miss(self) -> None:
        cache = SessionCache(ttl_seconds=60.0)
        assert cache.get("nonexistent") is None

    def test_put_then_get_returns_data(self) -> None:
        cache = SessionCache(ttl_seconds=60.0)
        data: dict[str, object] = {"id": "s1", "metadata": {"key": "val"}}
        cache.put("s1", data)
        assert cache.get("s1") == data

    def test_get_returns_none_after_ttl_expires(self) -> None:
        cache = SessionCache(ttl_seconds=10.0)
        cache.put("s1", {"id": "s1"})

        with patch("app.plugins.agent_memory.cache.time") as mock_time:
            mock_time.monotonic.return_value = time.monotonic() + 11.0
            assert cache.get("s1") is None

    def test_get_returns_data_within_ttl(self) -> None:
        cache = SessionCache(ttl_seconds=60.0)
        cache.put("s1", {"id": "s1"})
        assert cache.get("s1") is not None

    def test_put_overwrites_existing_entry(self) -> None:
        cache = SessionCache(ttl_seconds=60.0)
        cache.put("s1", {"version": 1})
        cache.put("s1", {"version": 2})
        result = cache.get("s1")
        assert result is not None
        assert result["version"] == 2

    def test_invalidate_removes_entry(self) -> None:
        cache = SessionCache(ttl_seconds=60.0)
        cache.put("s1", {"id": "s1"})
        cache.invalidate("s1")
        assert cache.get("s1") is None

    def test_invalidate_noop_for_missing_key(self) -> None:
        cache = SessionCache(ttl_seconds=60.0)
        cache.invalidate("nonexistent")

    def test_clear_removes_all_entries(self) -> None:
        cache = SessionCache(ttl_seconds=60.0)
        cache.put("s1", {"id": "s1"})
        cache.put("s2", {"id": "s2"})
        cache.clear()
        assert cache.get("s1") is None
        assert cache.get("s2") is None

    def test_get_returns_copy_not_reference(self) -> None:
        cache = SessionCache(ttl_seconds=60.0)
        cache.put("s1", {"id": "s1", "metadata": {"key": "original"}})

        first = cache.get("s1")
        assert first is not None
        first["metadata"] = {"key": "mutated"}

        second = cache.get("s1")
        assert second is not None
        assert second["metadata"] == {"key": "original"}
