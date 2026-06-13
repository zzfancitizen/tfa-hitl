from __future__ import annotations

import os
from unittest.mock import patch


from app.plugins.contracts import CheckpointEvictor, ContextStore, MemoryPlugin
from langgraph.checkpoint.base import BaseCheckpointSaver


class TestAgentMemoryPluginProtocol:
    def test_satisfies_memory_plugin_protocol(self) -> None:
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
            plugin = AgentMemoryPlugin()
            assert isinstance(plugin, MemoryPlugin)


class TestAgentMemoryPluginContextStore:
    def test_create_context_store_returns_context_store(self) -> None:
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
            plugin = AgentMemoryPlugin()
            store = plugin.create_context_store()
            assert isinstance(store, ContextStore)


class TestAgentMemoryPluginCheckpointer:
    def test_create_checkpointer_returns_base_checkpoint_saver(self) -> None:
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
            plugin = AgentMemoryPlugin()
            checkpointer = plugin.create_checkpointer()
            assert isinstance(checkpointer, BaseCheckpointSaver)


class TestAgentMemoryPluginEvictor:
    def test_create_evictor_returns_checkpoint_evictor(self) -> None:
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
            plugin = AgentMemoryPlugin()
            checkpointer = plugin.create_checkpointer()
            evictor = plugin.create_evictor(checkpointer)
            assert isinstance(evictor, CheckpointEvictor)


class TestAgentMemoryPluginConfiguration:
    def test_uses_env_vars_for_agent_id(self) -> None:
        from app.plugins.agent_memory.plugin import AgentMemoryPlugin

        with patch.dict(
            os.environ,
            {
                "AGENT_MEMORY_BASE_URL": "http://test",
                "AGENT_MEMORY_TOKEN_URL": "http://test/token",
                "AGENT_MEMORY_CLIENT_ID": "test-id",
                "AGENT_MEMORY_CLIENT_SECRET": "test-secret",
                "AGENT_ID": "custom-agent",
            },
        ):
            plugin = AgentMemoryPlugin()
            assert plugin._agent_id == "custom-agent"

    def test_uses_env_vars_for_invoker_id(self) -> None:
        from app.plugins.agent_memory.plugin import AgentMemoryPlugin

        with patch.dict(
            os.environ,
            {
                "AGENT_MEMORY_BASE_URL": "http://test",
                "AGENT_MEMORY_TOKEN_URL": "http://test/token",
                "AGENT_MEMORY_CLIENT_ID": "test-id",
                "AGENT_MEMORY_CLIENT_SECRET": "test-secret",
                "DEFAULT_INVOKER_ID": "custom-invoker",
            },
        ):
            plugin = AgentMemoryPlugin()
            assert plugin._invoker_id == "custom-invoker"

    def test_uses_env_vars_for_ttl(self) -> None:
        from app.plugins.agent_memory.plugin import AgentMemoryPlugin

        with patch.dict(
            os.environ,
            {
                "AGENT_MEMORY_BASE_URL": "http://test",
                "AGENT_MEMORY_TOKEN_URL": "http://test/token",
                "AGENT_MEMORY_CLIENT_ID": "test-id",
                "AGENT_MEMORY_CLIENT_SECRET": "test-secret",
                "SESSION_TTL_SECONDS": "3600",
            },
        ):
            plugin = AgentMemoryPlugin()
            assert plugin._ttl_seconds == 3600.0

    def test_accepts_explicit_parameters(self) -> None:
        from app.plugins.agent_memory.plugin import AgentMemoryPlugin

        plugin = AgentMemoryPlugin(
            base_url="http://explicit",
            token_url="http://explicit/token",
            client_id="explicit-id",
            client_secret="explicit-secret",
            agent_id="explicit-agent",
            invoker_id="explicit-invoker",
            ttl_seconds=600.0,
        )

        assert plugin._agent_id == "explicit-agent"
        assert plugin._invoker_id == "explicit-invoker"
        assert plugin._ttl_seconds == 600.0

    def test_default_values_when_env_vars_missing(self) -> None:
        from app.plugins.agent_memory.plugin import AgentMemoryPlugin

        with patch.dict(
            os.environ,
            {
                "AGENT_MEMORY_BASE_URL": "http://test",
                "AGENT_MEMORY_TOKEN_URL": "http://test/token",
                "AGENT_MEMORY_CLIENT_ID": "test-id",
                "AGENT_MEMORY_CLIENT_SECRET": "test-secret",
            },
            clear=True,
        ):
            plugin = AgentMemoryPlugin()
            assert plugin._agent_id == "treasury-transaction-agent"
            assert plugin._invoker_id == "a2a-user"
            assert plugin._ttl_seconds == 3600.0
