from __future__ import annotations

import os
from unittest.mock import patch

from app.changer.hitl.store import InMemoryPendingActionStore, PendingActionStore
from app.plugins.in_memory import InMemoryPlugin


def test_in_memory_plugin_creates_pending_action_store() -> None:
    store = InMemoryPlugin().create_pending_action_store()

    assert isinstance(store, InMemoryPendingActionStore)
    assert isinstance(store, PendingActionStore)


def test_agent_memory_plugin_creates_pending_action_store() -> None:
    from app.plugins.agent_memory.pending_action_store import AgentMemoryPendingActionStore
    from app.plugins.agent_memory.plugin import AgentMemoryPlugin

    with patch.dict(
        os.environ,
        {
            "AGENT_MEMORY_BASE_URL": "http://test",
            "AGENT_MEMORY_TOKEN_URL": "http://test/token",
            "AGENT_MEMORY_CLIENT_ID": "test-id",
            "AGENT_MEMORY_CLIENT_SECRET": "test-secret",
        },
    ):
        store = AgentMemoryPlugin().create_pending_action_store()

    assert isinstance(store, AgentMemoryPendingActionStore)
    assert isinstance(store, PendingActionStore)

