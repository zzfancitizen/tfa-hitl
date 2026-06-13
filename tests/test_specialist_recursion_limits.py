from __future__ import annotations

import unittest
from unittest.mock import AsyncMock, MagicMock


class ProposalRecursionLimitTests(unittest.IsolatedAsyncioTestCase):
    async def test_run_uses_enforcer_recursion_limit(self) -> None:
        from app.guardrails.enforcer import Enforcer

        mock_enforcer = MagicMock(spec=Enforcer)
        mock_limits = MagicMock()
        mock_limits.graph_recursion_limit = 30
        mock_enforcer.config.enforcement.limits = mock_limits
        mock_enforcer.disabled_skills_for.return_value = set()
        mock_enforcer.disabled_tools_for.return_value = set()
        mock_enforcer.get_prompt_rules_for.return_value = []

        from langchain_core.messages import AIMessage

        llm_mock = MagicMock()
        llm_mock.bind_tools.return_value = llm_mock

        async def fake_ainvoke(messages, **kwargs):
            return AIMessage(
                content='{"status":"success","proposalCase":"amount_increase","message":"done"}'
            )

        llm_mock.ainvoke = fake_ainvoke

        from app.proposal.agent import ProposalAgent

        agent = ProposalAgent(llm=llm_mock, enforcer=mock_enforcer)

        mock_graph = MagicMock()
        mock_graph.ainvoke = AsyncMock(
            return_value={
                "messages": [
                    AIMessage(
                        content='{"status":"success","proposalCase":"amount_increase","message":"done"}'
                    )
                ]
            }
        )
        _state = MagicMock()
        _state.values = {"messages": []}
        mock_graph.aget_state = AsyncMock(return_value=_state)
        agent.graph = mock_graph

        await agent.run("test request", "ctx-1")

        call_args = mock_graph.ainvoke.call_args
        config = (
            call_args[0][1] if len(call_args[0]) > 1 else call_args[1].get("config")
        )
        self.assertEqual(config["recursion_limit"], 30)

    async def test_run_falls_back_to_default_when_no_enforcer(self) -> None:
        from langchain_core.messages import AIMessage

        llm_mock = MagicMock()
        llm_mock.bind_tools.return_value = llm_mock

        async def fake_ainvoke(messages, **kwargs):
            return AIMessage(
                content='{"status":"success","proposalCase":"amount_increase","message":"done"}'
            )

        llm_mock.ainvoke = fake_ainvoke

        from app.proposal.agent import ProposalAgent

        agent = ProposalAgent(llm=llm_mock)
        agent._enforcer = None

        mock_graph = MagicMock()
        mock_graph.ainvoke = AsyncMock(
            return_value={
                "messages": [
                    AIMessage(
                        content='{"status":"success","proposalCase":"amount_increase","message":"done"}'
                    )
                ]
            }
        )
        _state = MagicMock()
        _state.values = {"messages": []}
        mock_graph.aget_state = AsyncMock(return_value=_state)
        agent.graph = mock_graph

        await agent.run("test request", "ctx-1")

        call_args = mock_graph.ainvoke.call_args
        config = (
            call_args[0][1] if len(call_args[0]) > 1 else call_args[1].get("config")
        )
        self.assertEqual(config["recursion_limit"], 50)


class ChangerRecursionLimitTests(unittest.IsolatedAsyncioTestCase):
    async def test_run_uses_enforcer_recursion_limit(self) -> None:
        from app.guardrails.enforcer import Enforcer

        mock_enforcer = MagicMock(spec=Enforcer)
        mock_limits = MagicMock()
        mock_limits.graph_recursion_limit = 20
        mock_enforcer.config.enforcement.limits = mock_limits
        mock_enforcer.disabled_skills_for.return_value = set()
        mock_enforcer.disabled_tools_for.return_value = set()
        mock_enforcer.get_prompt_rules_for.return_value = []

        from langchain_core.messages import AIMessage

        llm_mock = MagicMock()
        llm_mock.bind_tools.return_value = llm_mock

        async def fake_ainvoke(messages, **kwargs):
            return AIMessage(
                content='{"status":"success","changeCase":"amount_increase","message":"done"}'
            )

        llm_mock.ainvoke = fake_ainvoke

        from app.changer.agent import ChangerAgent

        agent = ChangerAgent(llm=llm_mock, enforcer=mock_enforcer)

        mock_graph = MagicMock()
        mock_graph.ainvoke = AsyncMock(
            return_value={
                "messages": [
                    AIMessage(
                        content='{"status":"success","changeCase":"amount_increase","message":"done"}'
                    )
                ]
            }
        )
        agent.graph = mock_graph

        await agent.run("test request", "ctx-1")

        call_args = mock_graph.ainvoke.call_args
        config = (
            call_args[0][1] if len(call_args[0]) > 1 else call_args[1].get("config")
        )
        self.assertEqual(config["recursion_limit"], 20)

    async def test_run_falls_back_to_default_when_no_enforcer(self) -> None:
        from langchain_core.messages import AIMessage

        llm_mock = MagicMock()
        llm_mock.bind_tools.return_value = llm_mock

        async def fake_ainvoke(messages, **kwargs):
            return AIMessage(
                content='{"status":"success","changeCase":"amount_increase","message":"done"}'
            )

        llm_mock.ainvoke = fake_ainvoke

        from app.changer.agent import ChangerAgent

        agent = ChangerAgent(llm=llm_mock)
        agent._enforcer = None

        mock_graph = MagicMock()
        mock_graph.ainvoke = AsyncMock(
            return_value={
                "messages": [
                    AIMessage(
                        content='{"status":"success","changeCase":"amount_increase","message":"done"}'
                    )
                ]
            }
        )
        agent.graph = mock_graph

        await agent.run("test request", "ctx-1")

        call_args = mock_graph.ainvoke.call_args
        config = (
            call_args[0][1] if len(call_args[0]) > 1 else call_args[1].get("config")
        )
        self.assertEqual(config["recursion_limit"], 50)


if __name__ == "__main__":
    unittest.main()
