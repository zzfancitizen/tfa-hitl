from __future__ import annotations

import os
from unittest.mock import AsyncMock, patch

import pytest

from app.common.types import CaseContext
from app.plugins.agent_memory import AgentMemoryPlugin
from app.plugins.agent_memory.context_store import AgentMemoryContextStore
from app.plugins.agent_memory.evictor import AgentMemoryEvictor
from app.plugins.contracts import (
    CheckpointEvictor,
    ContextStore,
    MemoryPlugin,
)
from langgraph.checkpoint.base import BaseCheckpointSaver


def _make_plugin() -> AgentMemoryPlugin:
    return AgentMemoryPlugin(
        base_url="http://test-memory",
        token_url="http://test-memory/token",
        client_id="test-id",
        client_secret="test-secret",
        agent_id="test-agent",
        invoker_id="test-invoker",
    )


class TestAgentMemoryPluginSatisfiesProtocol:
    def test_satisfies_memory_plugin_protocol(self) -> None:
        plugin = _make_plugin()
        assert isinstance(plugin, MemoryPlugin)

    def test_create_context_store_returns_context_store(self) -> None:
        plugin = _make_plugin()
        store = plugin.create_context_store()
        assert isinstance(store, ContextStore)

    def test_create_checkpointer_returns_base_checkpoint_saver(self) -> None:
        plugin = _make_plugin()
        cp = plugin.create_checkpointer()
        assert isinstance(cp, BaseCheckpointSaver)

    def test_create_evictor_returns_checkpoint_evictor(self) -> None:
        plugin = _make_plugin()
        cp = plugin.create_checkpointer()
        evictor = plugin.create_evictor(cp)
        assert isinstance(evictor, CheckpointEvictor)


class TestResolverWiresAgentMemoryPlugin:
    def test_agent_memory_env_resolves_to_agent_memory_plugin(self) -> None:
        with patch.dict(
            os.environ,
            {
                "MEMORY_PLUGIN": "agent_memory",
                "AGENT_MEMORY_BASE_URL": "http://test",
                "AGENT_MEMORY_TOKEN_URL": "http://test/token",
                "AGENT_MEMORY_CLIENT_ID": "cid",
                "AGENT_MEMORY_CLIENT_SECRET": "csecret",
            },
            clear=True,
        ):
            from app.plugins.resolver import resolve_memory_plugin

            resolve_memory_plugin.cache_clear()
            plugin = resolve_memory_plugin()
        assert isinstance(plugin, AgentMemoryPlugin)
        assert isinstance(plugin, MemoryPlugin)
        resolve_memory_plugin.cache_clear()


class TestAllAgentsReceiveSameMemoryPlugin:
    def test_dispatch_builder_gives_sub_agents_shared_memory_plugin(self) -> None:
        plugin = _make_plugin()

        with (
            patch(
                "app.proposal.agent.ProposalAgent.__init__", return_value=None
            ) as prop_init,
            patch(
                "app.changer.agent.ChangerAgent.__init__", return_value=None
            ) as chg_init,
            patch("app.proposal.agent.ProposalAgent.run", new_callable=AsyncMock),
            patch("app.changer.agent.ChangerAgent.run", new_callable=AsyncMock),
        ):
            from app.supervisor.utils.dispatch_builder import (
                build_default_dispatch_backend,
            )

            build_default_dispatch_backend(memory_plugin=plugin)

            prop_plugin = prop_init.call_args.kwargs.get("memory_plugin")
            chg_plugin = chg_init.call_args.kwargs.get("memory_plugin")

            assert prop_plugin is plugin
            assert chg_plugin is plugin

            prop_ns = prop_init.call_args.kwargs.get("memory_namespace")
            chg_ns = chg_init.call_args.kwargs.get("memory_namespace")

            assert prop_ns == "proposal"
            assert chg_ns == "changer"


class TestAgentMemoryCheckpointerPerAgent:
    def test_each_agent_gets_distinct_checkpointer_instance(self) -> None:
        from app.plugins.agent_memory.hybrid_checkpointer import HybridCheckpointer

        plugin = _make_plugin()
        cp1 = plugin.create_checkpointer()
        cp2 = plugin.create_checkpointer()
        cp3 = plugin.create_checkpointer()
        assert cp1 is not cp2
        assert cp2 is not cp3
        assert isinstance(cp1, HybridCheckpointer)
        assert isinstance(cp2, HybridCheckpointer)
        assert isinstance(cp3, HybridCheckpointer)

    def test_all_checkpointers_share_same_client(self) -> None:
        plugin = _make_plugin()
        cp1 = plugin.create_checkpointer()
        cp2 = plugin.create_checkpointer()
        assert cp1._client is cp2._client


class TestAgentMemoryContextStoreRoundtrip:
    @pytest.mark.asyncio
    async def test_set_then_get_returns_case_context(self) -> None:
        mock_client = AsyncMock()
        mock_client.get_or_create_session = AsyncMock(return_value="sess-1")
        mock_client.get_session = AsyncMock(return_value={"metadata": "{}"})
        mock_client.update_session = AsyncMock(return_value={})

        store = AgentMemoryContextStore(mock_client, "agent-1", "invoker-1")

        ctx = CaseContext(fields={"company_code": "1000", "case": "proposal"})

        await store._set_async("ctx-123", ctx)

        mock_client.update_session.assert_called_once()
        call_kwargs = mock_client.update_session.call_args
        metadata = call_kwargs.kwargs.get("metadata") or call_kwargs.args[1]
        assert metadata["treasury_case_context"] == {
            "company_code": "1000",
            "case": "proposal",
        }

    @pytest.mark.asyncio
    async def test_get_returns_none_when_no_context_stored(self) -> None:
        mock_client = AsyncMock()
        mock_client.get_or_create_session = AsyncMock(return_value="sess-1")
        mock_client.get_session = AsyncMock(return_value={"metadata": "{}"})

        store = AgentMemoryContextStore(mock_client, "agent-1", "invoker-1")
        result = await store._get_async("ctx-new")
        assert result is None


class TestAgentMemoryEvictorWiring:
    def test_evictor_receives_correct_agent_id_and_ttl(self) -> None:
        plugin = AgentMemoryPlugin(
            base_url="http://test",
            token_url="http://test/token",
            client_id="cid",
            client_secret="csecret",
            agent_id="my-agent",
            ttl_seconds=7200.0,
        )
        cp = plugin.create_checkpointer()
        evictor = plugin.create_evictor(cp)
        assert isinstance(evictor, AgentMemoryEvictor)
        assert evictor._agent_id == "my-agent"
        assert evictor._ttl_seconds == 7200.0


class TestCheckpointerSaveAndLoadRoundtrip:
    @pytest.mark.asyncio
    async def test_aput_does_not_call_agent_memory(self) -> None:
        from app.plugins.agent_memory.hybrid_checkpointer import HybridCheckpointer

        mock_client = AsyncMock()
        mock_client.get_or_create_session = AsyncMock(return_value="sess-round")
        mock_client.get_chat_history = AsyncMock(return_value=[])
        mock_client.get_session = AsyncMock(
            return_value={"metadata": "{}", "updatedAt": "2099-01-01T00:00:00.000Z"}
        )
        mock_client.add_chat_messages = AsyncMock(return_value={})

        cp = HybridCheckpointer(mock_client, "agent-1", "invoker-1")

        from langchain_core.messages import HumanMessage

        config = {"configurable": {"thread_id": "thread-1"}}

        await cp.aget_tuple(config)

        checkpoint = {
            "v": 1,
            "id": "sess-round",
            "ts": "",
            "channel_values": {"messages": [HumanMessage(content="hello")]},
            "channel_versions": {"messages": 1},
            "versions_seen": {},
        }
        metadata = {"source": "loop", "step": 0, "parents": {}}

        result_config = await cp.aput(config, checkpoint, metadata)
        assert result_config == config
        mock_client.add_chat_messages.assert_not_called()

    @pytest.mark.asyncio
    async def test_aget_tuple_returns_none_for_empty_history(self) -> None:
        from app.plugins.agent_memory.hybrid_checkpointer import HybridCheckpointer

        mock_client = AsyncMock()
        mock_client.get_or_create_session = AsyncMock(return_value="sess-empty")
        mock_client.get_chat_history = AsyncMock(return_value=[])
        mock_client.get_session = AsyncMock(
            return_value={"metadata": "{}", "updatedAt": "2099-01-01T00:00:00.000Z"}
        )

        cp = HybridCheckpointer(mock_client, "agent-1", "invoker-1")
        config = {"configurable": {"thread_id": "thread-empty"}}
        result = await cp.aget_tuple(config)
        assert result is None

    @pytest.mark.asyncio
    async def test_flush_persists_only_new_visible_messages(self) -> None:
        from app.plugins.agent_memory.hybrid_checkpointer import HybridCheckpointer

        mock_client = AsyncMock()
        mock_client.get_or_create_session = AsyncMock(return_value="sess-dup")
        mock_client.get_chat_history = AsyncMock(
            return_value=[{"role": "human", "content": "hello"}]
        )
        mock_client.get_session = AsyncMock(
            return_value={"metadata": "{}", "updatedAt": "2099-01-01T00:00:00.000Z"}
        )
        mock_client.add_chat_messages = AsyncMock(return_value={})

        cp = HybridCheckpointer(mock_client, "agent-1", "invoker-1")

        from langchain_core.messages import AIMessage, HumanMessage

        config = {"configurable": {"thread_id": "thread-dup"}}

        await cp.aget_tuple(config)

        checkpoint = {
            "v": 1,
            "id": "sess-dup",
            "ts": "",
            "channel_values": {
                "messages": [
                    HumanMessage(content="hello"),
                    AIMessage(content="world"),
                ]
            },
            "channel_versions": {"messages": 2},
            "versions_seen": {},
        }

        await cp.aput(config, checkpoint, {"source": "loop", "step": 1, "parents": {}})
        await cp.flush("thread-dup")

        mock_client.add_chat_messages.assert_called_once()
        saved = mock_client.add_chat_messages.call_args[0][1]
        assert len(saved) == 1
        assert saved[0]["role"] == "ai"
        assert saved[0]["content"] == "world"
