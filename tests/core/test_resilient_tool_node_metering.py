from __future__ import annotations

import unittest
from unittest.mock import AsyncMock

from langchain_core.messages import AIMessage, ToolMessage

from app.core.resilient_tool_node import ResilientToolNode


def _state(*, tool_name: str, tool_call_id: str = "tc-1") -> dict[str, object]:
    return {
        "messages": [
            AIMessage(
                content="",
                tool_calls=[{"name": tool_name, "args": {}, "id": tool_call_id}],
            )
        ]
    }


class ResilientToolNodeMeteringTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        import app.core.metering as metering

        metering._reset_module_state_for_tests()

    async def test_successful_tool_invocation_records_tool_call(self) -> None:
        inner = AsyncMock()
        inner.ainvoke = AsyncMock(
            return_value={
                "messages": [ToolMessage(content="ok-result", tool_call_id="tc-1")]
            }
        )
        node = ResilientToolNode(inner, max_retries=2)
        await node(_state(tool_name="get_payment"))

        from app.core.metering import get_step_counter

        sc = get_step_counter()
        breakdown = sc.get_step_breakdown()
        self.assertEqual(breakdown.get("tool_call"), 1)
        self.assertEqual(sc.get_total_actions(), 1)

    async def test_error_response_records_retry_attempt_zero_step(self) -> None:
        inner = AsyncMock()
        inner.ainvoke = AsyncMock(
            return_value={
                "messages": [ToolMessage(content="Error: timeout", tool_call_id="tc-1")]
            }
        )
        node = ResilientToolNode(inner, max_retries=2)
        await node(_state(tool_name="get_payment"))

        from app.core.metering import get_step_counter

        sc = get_step_counter()
        breakdown = sc.get_step_breakdown()
        self.assertNotIn("tool_call", breakdown)
        zero_ops = sc.get_zero_step_operations()
        self.assertEqual(len(zero_ops), 1)
        self.assertEqual(zero_ops[0].step_type.value, "retry_attempt")
        self.assertEqual(zero_ops[0].tool_name, "get_payment")
        self.assertEqual(sc.get_total_actions(), 0)

    async def test_terminal_exception_records_technical_error(self) -> None:
        inner = AsyncMock()
        inner.ainvoke = AsyncMock(side_effect=RuntimeError("boom"))
        node = ResilientToolNode(inner, max_retries=2)
        with self.assertRaises(RuntimeError):
            await node(_state(tool_name="get_payment"))

        from app.core.metering import get_step_counter

        sc = get_step_counter()
        breakdown = sc.get_step_breakdown()
        self.assertNotIn("tool_call", breakdown)
        zero_ops = sc.get_zero_step_operations()
        self.assertTrue(any(z.step_type.value == "technical_error" for z in zero_ops))
        self.assertEqual(sc.get_total_actions(), 0)


if __name__ == "__main__":
    unittest.main()
