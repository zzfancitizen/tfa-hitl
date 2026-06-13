from __future__ import annotations

import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from app.supervisor.agent import SupervisorAgent


def _build_agent(llm_mock: MagicMock) -> SupervisorAgent:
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


def _make_response(*, tool_calls: list[dict] | None) -> MagicMock:
    response = MagicMock()
    response.tool_calls = tool_calls or []
    return response


class CallModelMeteringTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        import app.core.metering as metering

        metering._reset_module_state_for_tests()

    async def test_first_call_with_tool_calls_records_intent_audit_and_plan(
        self,
    ) -> None:
        response = _make_response(tool_calls=[{"name": "get_payment", "args": {}}])
        llm_mock = MagicMock()
        llm_mock.bind_tools.return_value = llm_mock
        llm_mock.ainvoke = AsyncMock(return_value=response)
        agent = _build_agent(llm_mock)

        from langchain_core.messages import HumanMessage

        state = {"messages": [HumanMessage(content="test")]}
        await agent._call_model(state)

        from app.core.metering import get_step_counter

        sc = get_step_counter()
        breakdown = sc.get_step_breakdown()
        self.assertEqual(breakdown.get("intent_classification"), 1)
        self.assertEqual(breakdown.get("plan_generation"), 1)
        self.assertNotIn("format_response", breakdown)
        self.assertEqual(sc.get_total_actions(), 1)

    async def test_first_call_no_tool_calls_records_intent_audit_and_format(
        self,
    ) -> None:
        response = _make_response(tool_calls=None)
        llm_mock = MagicMock()
        llm_mock.bind_tools.return_value = llm_mock
        llm_mock.ainvoke = AsyncMock(return_value=response)
        agent = _build_agent(llm_mock)

        from langchain_core.messages import HumanMessage

        state = {"messages": [HumanMessage(content="hi")]}
        await agent._call_model(state)

        from app.core.metering import get_step_counter

        sc = get_step_counter()
        breakdown = sc.get_step_breakdown()
        self.assertEqual(breakdown.get("intent_classification"), 1)
        self.assertEqual(breakdown.get("format_response"), 1)
        self.assertNotIn("plan_generation", breakdown)
        self.assertEqual(sc.get_total_actions(), 1)

    async def test_final_call_after_tool_calls_records_format_response(self) -> None:
        first_response = _make_response(
            tool_calls=[{"name": "get_payment", "args": {}}]
        )
        final_response = _make_response(tool_calls=None)
        llm_mock = MagicMock()
        llm_mock.bind_tools.return_value = llm_mock
        llm_mock.ainvoke = AsyncMock(side_effect=[first_response, final_response])
        agent = _build_agent(llm_mock)

        from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

        state1 = {"messages": [HumanMessage(content="test")]}
        await agent._call_model(state1)

        state2 = {
            "messages": [
                HumanMessage(content="test"),
                AIMessage(content=""),
                ToolMessage(content="result", tool_call_id="x"),
            ]
        }
        await agent._call_model(state2)

        from app.core.metering import get_step_counter

        sc = get_step_counter()
        breakdown = sc.get_step_breakdown()
        self.assertEqual(breakdown.get("intent_classification"), 1)
        self.assertEqual(breakdown.get("plan_generation"), 1)
        self.assertEqual(breakdown.get("format_response"), 1)
        self.assertEqual(sc.get_total_actions(), 2)


if __name__ == "__main__":
    unittest.main()
