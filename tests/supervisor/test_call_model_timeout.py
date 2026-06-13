from __future__ import annotations

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch


from app.supervisor.agent import (
    SupervisorAgent,
    _LLM_TIMEOUT_SECONDS,
    _DEFAULT_GRAPH_RECURSION_LIMIT,
)


class AsyncIteratorMock:
    """Async iterator that yields from a list."""

    def __init__(self, items: list) -> None:
        self._items = iter(items)

    def __aiter__(self) -> AsyncIteratorMock:
        return self

    async def __anext__(self) -> object:
        try:
            return next(self._items)
        except StopIteration:
            raise StopAsyncIteration


class CallModelTimeoutTests(unittest.IsolatedAsyncioTestCase):
    """Verify _call_model wraps ainvoke with a timeout."""

    def _build_agent(self, *, llm_mock: MagicMock) -> SupervisorAgent:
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

    async def test_call_model_raises_timeout_when_llm_exceeds_limit(self) -> None:
        async def slow_ainvoke(_messages: list) -> None:
            await asyncio.sleep(999)

        llm_mock = MagicMock()
        llm_mock.bind_tools.return_value = llm_mock
        llm_mock.ainvoke = slow_ainvoke

        from langchain_core.messages import HumanMessage

        agent = self._build_agent(llm_mock=llm_mock)
        state = {"messages": [HumanMessage(content="test")]}

        with patch.object(type(agent), "_LLM_TIMEOUT_SECONDS", new=0.05, create=True):
            pass

        original_timeout = _LLM_TIMEOUT_SECONDS
        try:
            import app.supervisor.agent as agent_module

            agent_module._LLM_TIMEOUT_SECONDS = 0.05
            with self.assertRaises(asyncio.TimeoutError):
                await agent._call_model(state)
        finally:
            agent_module._LLM_TIMEOUT_SECONDS = original_timeout

    async def test_call_model_succeeds_within_timeout(self) -> None:
        response_mock = MagicMock()
        response_mock.tool_calls = []

        llm_mock = MagicMock()
        llm_mock.bind_tools.return_value = llm_mock
        llm_mock.ainvoke = AsyncMock(return_value=response_mock)

        agent = self._build_agent(llm_mock=llm_mock)

        from langchain_core.messages import HumanMessage

        state = {"messages": [HumanMessage(content="test")]}

        result = await agent._call_model(state)

        self.assertIn("messages", result)
        self.assertEqual(result["messages"], [response_mock])


class GraphRecursionLimitTests(unittest.TestCase):
    """Verify recursion_limit constant is set and reasonable."""

    def test_recursion_limit_constant_is_reasonable(self) -> None:
        self.assertIsInstance(_DEFAULT_GRAPH_RECURSION_LIMIT, int)
        self.assertGreater(_DEFAULT_GRAPH_RECURSION_LIMIT, 0)
        self.assertLessEqual(_DEFAULT_GRAPH_RECURSION_LIMIT, 50)

    def test_recursion_limit_used_in_stream_config(self) -> None:
        loader = MagicMock()
        loader.format_skill_summaries_for_prompt.return_value = ""
        loader.get_all_names.return_value = []
        dispatch = MagicMock()
        llm_mock = MagicMock()
        llm_mock.bind_tools.return_value = llm_mock

        with patch(
            "app.supervisor.agent._build_default_dispatch_backend",
            return_value=dispatch,
        ):
            agent = SupervisorAgent(
                llm=llm_mock,
                skill_loader=loader,
                dispatch_backend=dispatch,
            )

        mock_graph = MagicMock()
        mock_state = MagicMock()
        mock_state.values = {"messages": []}
        mock_graph.aget_state = AsyncMock(return_value=mock_state)
        mock_graph.astream_events = MagicMock(return_value=AsyncIteratorMock([]))
        agent.graph = mock_graph

        import asyncio

        async def run() -> None:
            async for _ in agent.stream("test", "ctx-1"):
                pass

        asyncio.run(run())

        call_args = mock_graph.astream_events.call_args
        config = (
            call_args[0][1] if len(call_args[0]) > 1 else call_args[1].get("config")
        )
        self.assertEqual(config["recursion_limit"], _DEFAULT_GRAPH_RECURSION_LIMIT)


class LlmTimeoutConstantTests(unittest.TestCase):
    """Verify timeout constant exists and is reasonable."""

    def test_timeout_constant_is_positive_number(self) -> None:
        self.assertIsInstance(_LLM_TIMEOUT_SECONDS, (int, float))
        self.assertGreater(_LLM_TIMEOUT_SECONDS, 0)

    def test_timeout_is_at_least_30_seconds(self) -> None:
        self.assertGreaterEqual(_LLM_TIMEOUT_SECONDS, 30)

    def test_timeout_is_at_most_300_seconds(self) -> None:
        self.assertLessEqual(_LLM_TIMEOUT_SECONDS, 300)


if __name__ == "__main__":
    unittest.main()
