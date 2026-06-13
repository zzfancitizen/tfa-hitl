from __future__ import annotations

import unittest
from typing import Any
from unittest.mock import AsyncMock, MagicMock

from langchain_core.messages import AIMessage, ToolCall, ToolMessage

from app.core.resilient_tool_node import ResilientToolNode


def _make_tool_call(name: str, args: dict[str, Any], call_id: str) -> ToolCall:
    return {"name": name, "args": args, "id": call_id}


def _make_ai_message_with_tool_calls(
    tool_calls: list[ToolCall],
) -> AIMessage:
    return AIMessage(content="", tool_calls=tool_calls)


def _make_error_tool_message(call_id: str, error: str) -> ToolMessage:
    return ToolMessage(content=f"Error: {error}", tool_call_id=call_id)


def _make_fake_inner(
    *,
    return_value: dict[str, Any] | None = None,
    side_effect: Any = None,
) -> MagicMock:
    """Build a fake inner that mimics the Runnable protocol (.ainvoke only)."""
    fake = MagicMock()
    fake.ainvoke = AsyncMock(return_value=return_value, side_effect=side_effect)
    del fake.__call__
    return fake


class ResilientToolNodeTests(unittest.IsolatedAsyncioTestCase):
    async def test_first_error_passes_through(self) -> None:
        error_response = {
            "messages": [
                ToolMessage(
                    content="Error: connection refused",
                    tool_call_id="call_1",
                )
            ]
        }
        inner = _make_fake_inner(return_value=error_response)
        node = ResilientToolNode(inner, max_retries=2)

        state = {
            "messages": [
                _make_ai_message_with_tool_calls(
                    [_make_tool_call("fetch_deals", {}, "call_1")]
                )
            ]
        }
        result = await node(state)
        self.assertEqual(result, error_response)

    async def test_exceeding_max_retries_returns_stop_message(self) -> None:
        call_count = 0

        async def inner_side_effect(state: dict[str, Any]) -> dict[str, Any]:
            nonlocal call_count
            call_count += 1
            return {
                "messages": [
                    ToolMessage(
                        content=f"Error: connection refused attempt {call_count}",
                        tool_call_id=f"call_{call_count}",
                    )
                ]
            }

        inner = _make_fake_inner(side_effect=inner_side_effect)
        node = ResilientToolNode(inner, max_retries=2)

        for i in range(1, 3):
            state = {
                "messages": [
                    _make_ai_message_with_tool_calls(
                        [_make_tool_call("fetch_deals", {}, f"call_{i}")]
                    )
                ]
            }
            result = await node(state)

        state = {
            "messages": [
                _make_ai_message_with_tool_calls(
                    [_make_tool_call("fetch_deals", {}, "call_3")]
                )
            ]
        }
        result = await node(state)
        messages = result["messages"]
        self.assertEqual(len(messages), 1)
        self.assertIn("could not be completed", messages[0].content)

    async def test_success_resets_error_counter(self) -> None:
        inner = _make_fake_inner()
        node = ResilientToolNode(inner, max_retries=2)

        inner.ainvoke.return_value = {
            "messages": [ToolMessage(content="Error: timeout", tool_call_id="call_1")]
        }
        state = {
            "messages": [
                _make_ai_message_with_tool_calls(
                    [_make_tool_call("fetch_deals", {}, "call_1")]
                )
            ]
        }
        await node(state)

        inner.ainvoke.return_value = {
            "messages": [ToolMessage(content='{"result": "ok"}', tool_call_id="call_2")]
        }
        state = {
            "messages": [
                _make_ai_message_with_tool_calls(
                    [_make_tool_call("fetch_deals", {}, "call_2")]
                )
            ]
        }
        await node(state)

        inner.ainvoke.return_value = {
            "messages": [
                ToolMessage(content="Error: timeout again", tool_call_id="call_3")
            ]
        }
        state = {
            "messages": [
                _make_ai_message_with_tool_calls(
                    [_make_tool_call("fetch_deals", {}, "call_3")]
                )
            ]
        }
        result = await node(state)
        self.assertNotIn("could not be completed", result["messages"][0].content)

    async def test_different_tools_tracked_independently(self) -> None:
        inner = _make_fake_inner()
        node = ResilientToolNode(inner, max_retries=1)

        inner.ainvoke.return_value = {
            "messages": [ToolMessage(content="Error: fail", tool_call_id="call_1")]
        }
        state = {
            "messages": [
                _make_ai_message_with_tool_calls(
                    [_make_tool_call("fetch_deals", {}, "call_1")]
                )
            ]
        }
        await node(state)

        inner.ainvoke.return_value = {
            "messages": [ToolMessage(content="Error: fail", tool_call_id="call_2")]
        }
        state = {
            "messages": [
                _make_ai_message_with_tool_calls(
                    [_make_tool_call("fetch_instruments", {}, "call_2")]
                )
            ]
        }
        result = await node(state)
        self.assertNotIn("could not be completed", result["messages"][0].content)

    async def test_inner_invoked_via_ainvoke_not_call(self) -> None:
        inner = _make_fake_inner(
            return_value={
                "messages": [ToolMessage(content="ok", tool_call_id="call_1")]
            }
        )
        node = ResilientToolNode(inner, max_retries=2)

        state = {
            "messages": [
                _make_ai_message_with_tool_calls(
                    [_make_tool_call("fetch_deals", {}, "call_1")]
                )
            ]
        }
        await node(state)
        inner.ainvoke.assert_awaited_once_with(state)


class ResilientToolNodeBudgetTests(unittest.IsolatedAsyncioTestCase):
    async def test_budget_exceeded_blocks_tools(self) -> None:
        inner = _make_fake_inner(
            return_value={
                "messages": [
                    ToolMessage(content="ok", tool_call_id="call_1"),
                ]
            }
        )
        node = ResilientToolNode(inner, max_tool_calls=2)
        state = {
            "messages": [
                _make_ai_message_with_tool_calls(
                    [_make_tool_call("fetch_deals", {}, "call_1")]
                )
            ]
        }
        await node(state)
        await node(state)
        result = await node(state)
        messages = result["messages"]
        assert any("could not be completed" in msg.content for msg in messages)

    async def test_budget_zero_means_no_limit(self) -> None:
        inner = _make_fake_inner(
            return_value={
                "messages": [
                    ToolMessage(content="ok", tool_call_id="call_1"),
                ]
            }
        )
        node = ResilientToolNode(inner, max_tool_calls=0)
        state = {
            "messages": [
                _make_ai_message_with_tool_calls(
                    [_make_tool_call("fetch_deals", {}, "call_1")]
                )
            ]
        }
        for _ in range(10):
            result = await node(state)
        assert inner.ainvoke.await_count == 10

    async def test_reset_budget_resets_counter(self) -> None:
        inner = _make_fake_inner(
            return_value={
                "messages": [
                    ToolMessage(content="ok", tool_call_id="call_1"),
                ]
            }
        )
        node = ResilientToolNode(inner, max_tool_calls=2)
        state = {
            "messages": [
                _make_ai_message_with_tool_calls(
                    [_make_tool_call("fetch_deals", {}, "call_1")]
                )
            ]
        }
        await node(state)
        await node(state)
        node.reset_budget()
        await node(state)
        assert inner.ainvoke.await_count == 3


class ResilientToolNodeFromLimitsTests(unittest.IsolatedAsyncioTestCase):
    def test_from_limits_uses_config_values(self) -> None:
        from app.guardrails.types import EnforcementLimits

        limits = EnforcementLimits(max_tool_retries=5, max_odata_calls_per_request=20)
        inner = _make_fake_inner(
            return_value={
                "messages": [ToolMessage(content="ok", tool_call_id="call_1")]
            }
        )
        node = ResilientToolNode.from_limits(inner, limits)
        self.assertEqual(node._max_retries, 5)
        self.assertEqual(node._max_tool_calls, 20)

    def test_from_limits_default_limits(self) -> None:
        from app.guardrails.types import EnforcementLimits

        limits = EnforcementLimits()
        inner = _make_fake_inner(
            return_value={
                "messages": [ToolMessage(content="ok", tool_call_id="call_1")]
            }
        )
        node = ResilientToolNode.from_limits(inner, limits)
        self.assertEqual(node._max_retries, 2)
        self.assertEqual(node._max_tool_calls, 50)

    async def test_from_limits_node_enforces_budget(self) -> None:
        from app.guardrails.types import EnforcementLimits

        limits = EnforcementLimits(max_odata_calls_per_request=2)
        inner = _make_fake_inner(
            return_value={
                "messages": [ToolMessage(content="ok", tool_call_id="call_1")]
            }
        )
        node = ResilientToolNode.from_limits(inner, limits)

        state = {
            "messages": [
                _make_ai_message_with_tool_calls(
                    [_make_tool_call("fetch_deals", {}, "call_1")]
                )
            ]
        }
        await node(state)
        await node(state)
        result = await node(state)
        messages = result["messages"]
        assert any("could not be completed" in msg.content for msg in messages)


if __name__ == "__main__":
    unittest.main()
