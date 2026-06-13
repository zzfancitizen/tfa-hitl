from __future__ import annotations

import json
import unittest
from contextvars import ContextVar
from unittest.mock import AsyncMock, MagicMock, patch

from app.common.types import AgentResponse


def _make_agent_with_graph(mock_result: dict) -> object:
    from app.supervisor.agent import SupervisorAgent

    mock_graph = MagicMock()
    mock_graph.ainvoke = AsyncMock(return_value=mock_result)

    with patch.object(SupervisorAgent, "__init__", lambda self, **kw: None):
        agent = SupervisorAgent()
        agent._context_id = MagicMock()
        agent._context_id.set = MagicMock(return_value="token")
        agent._context_id.reset = MagicMock()
        agent._enforcer = None
        agent.graph = mock_graph
        agent._active_dispatches = {}
        agent._case_contexts = {}
        agent._llm_call_count_var = ContextVar(
            "test_supervisor_llm_call_count", default=0
        )
        agent._tool_call_count_var = ContextVar(
            "test_supervisor_tool_call_count", default=0
        )

    def _get_limits() -> object:
        limits = MagicMock()
        limits.graph_recursion_limit = 25
        return limits

    agent._get_limits = _get_limits
    return agent


class InvokeInRunningLoopTests(unittest.IsolatedAsyncioTestCase):
    async def test_invoke_works_inside_running_event_loop(self) -> None:
        mock_result = {"messages": [MagicMock(content="test response")]}
        agent = _make_agent_with_graph(mock_result)

        result = agent.invoke("hello", "ctx-1")

        self.assertIsInstance(result, AgentResponse)
        self.assertEqual(result.status, "completed")
        envelope = json.loads(result.message)
        self.assertEqual(envelope["Message"], "test response")

    async def test_invoke_propagates_status(self) -> None:
        cases = [
            ("awaiting_input", "Need more info"),
            ("await_confirm", "Please confirm"),
            ("error", "Something failed"),
        ]
        for status, message in cases:
            with self.subTest(status=status):
                specialist_json = json.dumps({"status": status, "message": message})
                mock_result = {"messages": [MagicMock(content=specialist_json)]}
                agent = _make_agent_with_graph(mock_result)

                result = agent.invoke("hello", "ctx-1")

                self.assertIsInstance(result, AgentResponse)
                self.assertEqual(result.status, status)


class AgentResponseStatusTests(unittest.TestCase):
    def test_await_confirm_is_valid_status(self) -> None:
        response = AgentResponse(status="await_confirm", message="Please confirm")
        self.assertEqual(response.status, "await_confirm")

    def test_all_agent_status_values_accepted(self) -> None:
        for status in ("awaiting_input", "completed", "error", "await_confirm"):
            response = AgentResponse(status=status, message="test")
            self.assertEqual(response.status, status)


if __name__ == "__main__":
    unittest.main()
