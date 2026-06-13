from __future__ import annotations

from unittest.mock import MagicMock

from app.plugins.in_memory import InMemoryPlugin


class TestAgentMemoryIsolation:
    def test_agents_get_distinct_checkpointers_from_same_plugin(self) -> None:
        from app.changer.agent import ChangerAgent
        from app.proposal.agent import ProposalAgent

        plugin = InMemoryPlugin()
        mock_backend = MagicMock()

        proposal = ProposalAgent(
            llm=MagicMock(),
            backend=mock_backend,
            instrument_read_backend=MagicMock(),
            memory_plugin=plugin,
        )
        changer = ChangerAgent(
            llm=MagicMock(),
            backend=mock_backend,
            memory_plugin=plugin,
        )

        assert proposal._checkpointer is not changer._checkpointer

    def test_writing_to_one_checkpointer_does_not_leak(self) -> None:
        from app.changer.agent import ChangerAgent
        from app.proposal.agent import ProposalAgent

        plugin = InMemoryPlugin()
        mock_backend = MagicMock()

        proposal = ProposalAgent(
            llm=MagicMock(),
            backend=mock_backend,
            instrument_read_backend=MagicMock(),
            memory_plugin=plugin,
        )
        changer = ChangerAgent(
            llm=MagicMock(),
            backend=mock_backend,
            memory_plugin=plugin,
        )

        proposal._checkpointer.storage["thread-proposal"] = {"": {"cp-1": ("data",)}}

        assert "thread-proposal" not in changer._checkpointer.storage


class TestHybridCheckpointerNamespaceScoping:
    def test_scoped_id_adds_namespace_prefix(self) -> None:
        from app.plugins.agent_memory.hybrid_checkpointer import HybridCheckpointer

        cp = HybridCheckpointer(
            MagicMock(), "agent-1", "invoker-1", namespace="supervisor"
        )
        assert cp._scoped_id("ctx-123") == "supervisor:ctx-123"

    def test_scoped_id_without_namespace_returns_raw_id(self) -> None:
        from app.plugins.agent_memory.hybrid_checkpointer import HybridCheckpointer

        cp = HybridCheckpointer(MagicMock(), "agent-1", "invoker-1")
        assert cp._scoped_id("ctx-123") == "ctx-123"

    def test_context_store_scoped_id_adds_namespace(self) -> None:
        from app.plugins.agent_memory.context_store import AgentMemoryContextStore

        store = AgentMemoryContextStore(
            MagicMock(), "agent-1", "invoker-1", namespace="supervisor"
        )
        assert store._scoped_id("ctx-123") == "supervisor:ctx-123"

    def test_context_store_scoped_id_without_namespace(self) -> None:
        from app.plugins.agent_memory.context_store import AgentMemoryContextStore

        store = AgentMemoryContextStore(MagicMock(), "agent-1", "invoker-1")
        assert store._scoped_id("ctx-123") == "ctx-123"
