from __future__ import annotations

import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from langchain_core.messages import AIMessage, HumanMessage

from app.supervisor.agent import SupervisorAgent


class AsyncIteratorMock:
    def __init__(self, items: list) -> None:
        self._items = iter(items)

    def __aiter__(self) -> AsyncIteratorMock:
        return self

    async def __anext__(self) -> object:
        try:
            return next(self._items)
        except StopIteration:
            raise StopAsyncIteration


def _build_test_agent(*, llm_mock: MagicMock) -> SupervisorAgent:
    loader = MagicMock()
    loader.format_skill_summaries_for_prompt.return_value = ""
    loader.get_all_names.return_value = []
    dispatch = MagicMock()
    with patch(
        "app.supervisor.agent._build_default_dispatch_backend",
        return_value=dispatch,
    ):
        agent = SupervisorAgent(
            llm=llm_mock,
            skill_loader=loader,
            dispatch_backend=dispatch,
        )
    return agent


class SupervisorConfigDrivenRecursionLimitTests(unittest.IsolatedAsyncioTestCase):
    async def test_stream_uses_enforcer_recursion_limit(self) -> None:
        from app.guardrails.enforcer import Enforcer

        mock_enforcer = MagicMock(spec=Enforcer)
        mock_limits = MagicMock()
        mock_limits.graph_recursion_limit = 25
        mock_enforcer.config.enforcement.limits = mock_limits
        mock_enforcer.disabled_skills_for.return_value = set()
        mock_enforcer.disabled_tools_for.return_value = set()
        mock_enforcer.get_prompt_rules_for.return_value = []

        llm_mock = MagicMock()
        llm_mock.bind_tools.return_value = llm_mock

        loader = MagicMock()
        loader.format_skill_summaries_for_prompt.return_value = ""
        loader.get_all_names.return_value = []
        dispatch = MagicMock()

        with patch(
            "app.supervisor.agent._build_default_dispatch_backend",
            return_value=dispatch,
        ):
            agent = SupervisorAgent(
                llm=llm_mock,
                skill_loader=loader,
                dispatch_backend=dispatch,
                enforcer=mock_enforcer,
            )

        mock_graph = MagicMock()
        mock_state = MagicMock()
        mock_state.values = {"messages": []}
        mock_graph.aget_state = AsyncMock(return_value=mock_state)
        mock_graph.astream_events = MagicMock(return_value=AsyncIteratorMock([]))
        agent.graph = mock_graph

        async for _ in agent.stream("test", "ctx-1"):
            pass

        call_args = mock_graph.astream_events.call_args
        config = (
            call_args[0][1] if len(call_args[0]) > 1 else call_args[1].get("config")
        )
        self.assertEqual(config["recursion_limit"], 25)

    async def test_stream_falls_back_to_default_when_no_enforcer(self) -> None:
        llm_mock = MagicMock()
        llm_mock.bind_tools.return_value = llm_mock

        agent = _build_test_agent(llm_mock=llm_mock)
        agent._enforcer = None

        mock_graph = MagicMock()
        mock_state = MagicMock()
        mock_state.values = {"messages": []}
        mock_graph.aget_state = AsyncMock(return_value=mock_state)
        mock_graph.astream_events = MagicMock(return_value=AsyncIteratorMock([]))
        agent.graph = mock_graph

        async for _ in agent.stream("test", "ctx-1"):
            pass

        call_args = mock_graph.astream_events.call_args
        config = (
            call_args[0][1] if len(call_args[0]) > 1 else call_args[1].get("config")
        )
        self.assertEqual(config["recursion_limit"], 50)


class SupervisorToolBudgetResetTests(unittest.IsolatedAsyncioTestCase):
    async def test_tool_node_budget_resets_per_stream_call(self) -> None:
        llm_mock = MagicMock()
        llm_mock.bind_tools.return_value = llm_mock
        agent = _build_test_agent(llm_mock=llm_mock)

        self.assertTrue(
            hasattr(agent, "_tool_node"),
            "SupervisorAgent must store ResilientToolNode as self._tool_node",
        )
        agent._tool_node._total_calls = 99

        mock_graph = MagicMock()
        mock_state = MagicMock()
        mock_state.values = {"messages": []}
        mock_graph.aget_state = AsyncMock(return_value=mock_state)
        mock_graph.astream_events = MagicMock(return_value=AsyncIteratorMock([]))
        agent.graph = mock_graph

        async for _ in agent.stream("test", "ctx-1"):
            pass

        self.assertEqual(agent._tool_node._total_calls, 0)


class SupervisorToolNodeFromLimitsTests(unittest.TestCase):
    def test_tool_node_uses_enforcer_limits(self) -> None:
        from app.guardrails.enforcer import Enforcer

        mock_enforcer = MagicMock(spec=Enforcer)
        mock_limits = MagicMock()
        mock_limits.max_tool_retries = 3
        mock_limits.max_odata_calls_per_request = 15
        mock_limits.graph_recursion_limit = 30
        mock_enforcer.config.enforcement.limits = mock_limits
        mock_enforcer.disabled_skills_for.return_value = set()
        mock_enforcer.disabled_tools_for.return_value = set()
        mock_enforcer.get_prompt_rules_for.return_value = []

        llm_mock = MagicMock()
        llm_mock.bind_tools.return_value = llm_mock

        loader = MagicMock()
        loader.format_skill_summaries_for_prompt.return_value = ""
        loader.get_all_names.return_value = []
        dispatch = MagicMock()

        with patch(
            "app.supervisor.agent._build_default_dispatch_backend",
            return_value=dispatch,
        ):
            agent = SupervisorAgent(
                llm=llm_mock,
                skill_loader=loader,
                dispatch_backend=dispatch,
                enforcer=mock_enforcer,
            )

        self.assertEqual(agent._tool_node._max_retries, 3)
        self.assertEqual(agent._tool_node._max_tool_calls, 15)


class SupervisorLlmCallLimitTests(unittest.IsolatedAsyncioTestCase):
    async def test_llm_call_limit_stops_loop(self) -> None:
        from app.guardrails.enforcer import Enforcer

        mock_enforcer = MagicMock(spec=Enforcer)
        mock_limits = MagicMock()
        mock_limits.max_llm_calls_per_request = 2
        mock_limits.max_tool_retries = 2
        mock_limits.max_odata_calls_per_request = 50
        mock_limits.graph_recursion_limit = 50
        mock_enforcer.config.enforcement.limits = mock_limits
        mock_enforcer.disabled_skills_for.return_value = set()
        mock_enforcer.disabled_tools_for.return_value = set()
        mock_enforcer.get_prompt_rules_for.return_value = []

        response_mock = MagicMock()
        response_mock.tool_calls = [{"name": "some_tool"}]
        response_mock.content = "thinking..."

        llm_mock = MagicMock()
        llm_mock.bind_tools.return_value = llm_mock
        llm_mock.ainvoke = AsyncMock(return_value=response_mock)

        loader = MagicMock()
        loader.format_skill_summaries_for_prompt.return_value = ""
        loader.get_all_names.return_value = []
        dispatch = MagicMock()

        with patch(
            "app.supervisor.agent._build_default_dispatch_backend",
            return_value=dispatch,
        ):
            agent = SupervisorAgent(
                llm=llm_mock,
                skill_loader=loader,
                dispatch_backend=dispatch,
                enforcer=mock_enforcer,
            )

        state = {"messages": [HumanMessage(content="test")]}

        await agent._call_model(state)
        await agent._call_model(state)
        result = await agent._call_model(state)

        messages = result["messages"]
        self.assertEqual(len(messages), 1)
        response = messages[0]
        self.assertIsInstance(response, AIMessage)
        self.assertFalse(response.tool_calls)
        self.assertIn("wrap up", response.content.lower())

    async def test_llm_call_count_resets_per_stream(self) -> None:
        llm_mock = MagicMock()
        llm_mock.bind_tools.return_value = llm_mock
        agent = _build_test_agent(llm_mock=llm_mock)

        agent._llm_call_count_var.set(99)

        mock_graph = MagicMock()
        mock_state = MagicMock()
        mock_state.values = {"messages": []}
        mock_graph.aget_state = AsyncMock(return_value=mock_state)
        mock_graph.astream_events = MagicMock(return_value=AsyncIteratorMock([]))
        agent.graph = mock_graph

        async for _ in agent.stream("test", "ctx-1"):
            pass

        self.assertEqual(agent._llm_call_count_var.get(), 0)

    async def test_llm_call_within_limit_succeeds(self) -> None:
        from app.guardrails.enforcer import Enforcer

        mock_enforcer = MagicMock(spec=Enforcer)
        mock_limits = MagicMock()
        mock_limits.max_llm_calls_per_request = 10
        mock_limits.max_tool_retries = 2
        mock_limits.max_odata_calls_per_request = 50
        mock_limits.graph_recursion_limit = 50
        mock_enforcer.config.enforcement.limits = mock_limits
        mock_enforcer.disabled_skills_for.return_value = set()
        mock_enforcer.disabled_tools_for.return_value = set()
        mock_enforcer.get_prompt_rules_for.return_value = []

        response_mock = MagicMock()
        response_mock.tool_calls = []
        response_mock.content = "Here is the answer"

        llm_mock = MagicMock()
        llm_mock.bind_tools.return_value = llm_mock
        llm_mock.ainvoke = AsyncMock(return_value=response_mock)

        loader = MagicMock()
        loader.format_skill_summaries_for_prompt.return_value = ""
        loader.get_all_names.return_value = []
        dispatch = MagicMock()

        with patch(
            "app.supervisor.agent._build_default_dispatch_backend",
            return_value=dispatch,
        ):
            agent = SupervisorAgent(
                llm=llm_mock,
                skill_loader=loader,
                dispatch_backend=dispatch,
                enforcer=mock_enforcer,
            )

        state = {"messages": [HumanMessage(content="test")]}
        result = await agent._call_model(state)

        messages = result["messages"]
        self.assertEqual(messages, [response_mock])


if __name__ == "__main__":
    unittest.main()
