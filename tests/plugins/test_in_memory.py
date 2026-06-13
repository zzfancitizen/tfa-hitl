from __future__ import annotations

import pytest

from app.common.types import CaseContext
from app.core.checkpoint_eviction import CheckpointEviction
from app.plugins.contracts import (
    CheckpointEvictor,
    ContextStore,
    MemoryPlugin,
)
from app.plugins.in_memory import InMemoryPlugin
from app.supervisor.agent import CaseContextStore
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver


class TestInMemoryPluginProtocol:
    def test_satisfies_protocol(self) -> None:
        assert isinstance(InMemoryPlugin(), MemoryPlugin)


class TestInMemoryPluginContextStore:
    def test_create_context_store_returns_context_store(self) -> None:
        store = InMemoryPlugin().create_context_store()
        assert isinstance(store, ContextStore)

    def test_create_context_store_returns_case_context_store(self) -> None:
        store = InMemoryPlugin().create_context_store()
        assert isinstance(store, CaseContextStore)

    def test_context_store_get_set_roundtrip(self) -> None:
        store = InMemoryPlugin().create_context_store()
        ctx = CaseContext(fields={"company_code": "1000"})
        store.set("ctx-1", ctx)
        retrieved = store.get("ctx-1")
        assert retrieved is not None
        assert retrieved.fields == {"company_code": "1000"}

    def test_context_store_get_missing_returns_none(self) -> None:
        store = InMemoryPlugin().create_context_store()
        assert store.get("nonexistent") is None

    def test_context_store_evict_returns_int(self) -> None:
        store = InMemoryPlugin().create_context_store()
        result = store.evict()
        assert isinstance(result, int)
        assert result == 0

    def test_custom_ttl_is_passed_through(self) -> None:
        plugin = InMemoryPlugin(context_ttl_seconds=60.0)
        store = plugin.create_context_store()
        ctx = CaseContext(fields={"k": "v"})
        from unittest.mock import patch

        fake_time = 1000.0
        with patch(
            "app.core.context_store.time.monotonic", side_effect=lambda: fake_time
        ):
            store.set("ctx-1", ctx)
        fake_time = 1061.0  # 61 seconds later, past TTL of 60
        with patch("app.core.context_store.time.monotonic", return_value=fake_time):
            assert store.get("ctx-1") is None


class TestInMemoryPluginCheckpointer:
    def test_create_checkpointer_returns_base_checkpoint_saver(self) -> None:
        cp = InMemoryPlugin().create_checkpointer()
        assert isinstance(cp, BaseCheckpointSaver)

    def test_create_checkpointer_returns_memory_saver(self) -> None:
        cp = InMemoryPlugin().create_checkpointer()
        assert isinstance(cp, MemorySaver)


class TestInMemoryPluginCheckpointerIsolation:
    def test_create_checkpointer_returns_distinct_instances(self) -> None:
        plugin = InMemoryPlugin()
        cp1 = plugin.create_checkpointer()
        cp2 = plugin.create_checkpointer()
        cp3 = plugin.create_checkpointer()
        assert cp1 is not cp2
        assert cp2 is not cp3
        assert cp1 is not cp3

    def test_checkpointer_instances_have_independent_storage(self) -> None:
        plugin = InMemoryPlugin()
        cp1 = plugin.create_checkpointer()
        cp2 = plugin.create_checkpointer()
        cp1.storage["thread-1"] = {"ns": {"cp-id": ("data",)}}
        assert "thread-1" not in cp2.storage


class TestInMemoryPluginEvictor:
    def test_create_evictor_returns_checkpoint_evictor(self) -> None:
        plugin = InMemoryPlugin()
        cp = plugin.create_checkpointer()
        evictor = plugin.create_evictor(cp)
        assert isinstance(evictor, CheckpointEvictor)

    def test_create_evictor_returns_checkpoint_eviction(self) -> None:
        plugin = InMemoryPlugin()
        cp = plugin.create_checkpointer()
        evictor = plugin.create_evictor(cp)
        assert isinstance(evictor, CheckpointEviction)

    def test_create_evictor_with_non_memory_saver_raises(self) -> None:
        plugin = InMemoryPlugin()
        with pytest.raises(TypeError, match="MemorySaver"):
            plugin.create_evictor(object())  # type: ignore[arg-type]
