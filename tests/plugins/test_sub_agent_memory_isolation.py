from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.plugins.in_memory import InMemoryPlugin


class TestFlushableMemorySaver:
    def test_create_checkpointer_has_flush_method(self) -> None:
        plugin = InMemoryPlugin()
        cp = plugin.create_checkpointer()
        assert hasattr(cp, "flush")
        assert callable(cp.flush)

    @pytest.mark.asyncio
    async def test_flush_is_noop_and_does_not_raise(self) -> None:
        plugin = InMemoryPlugin()
        cp = plugin.create_checkpointer()
        await cp.flush("any-thread-id")
        await cp.flush(None)
        await cp.flush()

    def test_checkpointer_is_still_memory_saver(self) -> None:
        from langgraph.checkpoint.memory import MemorySaver

        plugin = InMemoryPlugin()
        cp = plugin.create_checkpointer()
        assert isinstance(cp, MemorySaver)


class TestDispatchBuilderSubAgentMemory:
    def test_sub_agents_receive_passed_memory_plugin(self) -> None:
        mock_plugin = MagicMock()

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

            build_default_dispatch_backend(memory_plugin=mock_plugin)

            prop_plugin = prop_init.call_args.kwargs.get("memory_plugin")
            chg_plugin = chg_init.call_args.kwargs.get("memory_plugin")

            assert prop_plugin is mock_plugin
            assert chg_plugin is mock_plugin

    def test_sub_agents_receive_distinct_namespaces(self) -> None:
        from app.plugins.agent_memory import AgentMemoryPlugin

        plugin = AgentMemoryPlugin(
            base_url="http://test",
            token_url="http://test/token",
            client_id="cid",
            client_secret="csecret",
        )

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

            prop_ns = prop_init.call_args.kwargs.get("memory_namespace")
            chg_ns = chg_init.call_args.kwargs.get("memory_namespace")

            assert prop_ns == "proposal"
            assert chg_ns == "changer"
