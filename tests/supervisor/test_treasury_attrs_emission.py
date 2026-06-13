"""Integration test: supervisor.stream() emits treasury.* span attrs.

The supervisor's ``on_tool_end`` event handler runs each tool's output
through ``extract_treasury_attrs`` (from ``app.supervisor.utils.telemetry_attrs``)
and forwards every returned ``(key, value)`` pair to ``add_span_attribute``.

These tests drive ``stream()`` with fabricated LangGraph tool events and
spy on ``add_span_attribute`` to confirm the wiring is intact for both
MCP first-class tools and the legacy LangChain ``@tool`` wrappers.
"""

from __future__ import annotations

import json
import unittest
from unittest.mock import AsyncMock, MagicMock, patch


class SupervisorStreamTreasuryAttrsTests(unittest.IsolatedAsyncioTestCase):
    """G5: supervisor.stream() emits treasury.* span attrs on on_tool_end."""

    def _make_agent(self) -> object:
        from app.supervisor.agent import SupervisorAgent
        from app.supervisor.dispatch_contract import NoopDispatchBackend

        mock_llm = MagicMock()
        mock_llm.bind_tools = MagicMock(return_value=mock_llm)
        return SupervisorAgent(
            llm=mock_llm,
            dispatch_backend=NoopDispatchBackend(),
        )

    async def _drive_stream(
        self, fake_events: list[dict[str, object]]
    ) -> list[tuple[str, str]]:
        agent = self._make_agent()

        final_msg = MagicMock()
        final_msg.content = "done"
        final_msg.tool_calls = []

        async def fake_astream_events(
            inputs: object, config: object, version: str = "v2"
        ):
            for evt in fake_events:
                yield evt

        agent.graph.astream_events = fake_astream_events
        mock_state = MagicMock()
        mock_state.values = {"messages": [final_msg]}
        agent.graph.aget_state = AsyncMock(return_value=mock_state)

        captured: list[tuple[str, str]] = []

        def fake_add_span_attribute(key: str, value: str) -> None:
            captured.append((key, value))

        with patch(
            "app.supervisor.agent.add_span_attribute",
            side_effect=fake_add_span_attribute,
        ):
            async for _ in agent.stream("query", "ctx-treasury"):
                pass

        return captured

    async def test_emits_treasury_attrs_for_mcp_list_financial_transaction(
        self,
    ) -> None:
        """V2 MCP list tool: deal_count + first record fields surface as span attrs."""
        deals_output = json.dumps(
            {
                "d": {
                    "results": [
                        {
                            "CompanyCode": "1000",
                            "FinancialTransaction": "FT-1",
                            "FinancialInstrumentProductType": "55A",
                            "FinancialInstrTransactionType": "200",
                        }
                    ]
                }
            }
        )
        tool_name = "mcp_TreaFinMCP_V2_list_Financial_Transaction"
        fake_events = [
            {
                "event": "on_tool_start",
                "name": tool_name,
                "run_id": "r-1",
                "data": {},
            },
            {
                "event": "on_tool_end",
                "name": tool_name,
                "run_id": "r-1",
                "data": {"output": deals_output},
            },
        ]

        captured = await self._drive_stream(fake_events)
        captured_dict = dict(captured)

        self.assertEqual(captured_dict.get("treasury.company_code"), "1000")
        self.assertEqual(captured_dict.get("treasury.deal_count"), "1")
        self.assertEqual(captured_dict.get("treasury.product_type"), "55A")
        self.assertEqual(captured_dict.get("treasury.financial_transaction"), "FT-1")

    async def test_emits_treasury_attrs_for_change_amount_increase(self) -> None:
        """LangChain change tool: confirmation phase fields surface as span attrs."""
        change_output = json.dumps(
            {
                "confirmation": {
                    "company_code": "2000",
                    "financial_transaction_number": "FT-2",
                    "product_type": "51A",
                    "transaction_type": "200",
                }
            }
        )
        fake_events = [
            {
                "event": "on_tool_start",
                "name": "change_amount_increase",
                "run_id": "r-2",
                "data": {},
            },
            {
                "event": "on_tool_end",
                "name": "change_amount_increase",
                "run_id": "r-2",
                "data": {"output": change_output},
            },
        ]

        captured = await self._drive_stream(fake_events)
        captured_dict = dict(captured)

        self.assertEqual(captured_dict.get("treasury.company_code"), "2000")
        self.assertEqual(captured_dict.get("treasury.financial_transaction"), "FT-2")
        self.assertEqual(captured_dict.get("treasury.product_type"), "51A")
        self.assertEqual(captured_dict.get("treasury.transaction_type"), "200")

    async def test_emits_no_treasury_attrs_for_unknown_tool(self) -> None:
        """Skill loaders, helper tools, etc. do not emit treasury.* attrs."""
        fake_events = [
            {
                "event": "on_tool_start",
                "name": "load_skill_body",
                "run_id": "r-3",
                "data": {},
            },
            {
                "event": "on_tool_end",
                "name": "load_skill_body",
                "run_id": "r-3",
                "data": {"output": '{"some": "data"}'},
            },
        ]

        captured = await self._drive_stream(fake_events)
        treasury_keys = [k for k, _ in captured if k.startswith("treasury.")]
        self.assertEqual(treasury_keys, [])

    async def test_emits_treasury_attrs_when_output_content_is_list(self) -> None:
        """A2A-style outputs arrive as objects with ``.content`` of list shape;
        the supervisor flattens them to a string before extraction.
        """
        deals_json = json.dumps(
            {
                "d": {
                    "results": [
                        {
                            "CompanyCode": "3000",
                            "FinancialTransaction": "FT-3",
                            "FinancialInstrumentProductType": "55A",
                        }
                    ]
                }
            }
        )
        tool_message = MagicMock()
        tool_message.content = [{"type": "text", "text": deals_json}]

        tool_name = "mcp_TreaFinMCP_V2_list_Financial_Transaction"
        fake_events = [
            {
                "event": "on_tool_start",
                "name": tool_name,
                "run_id": "r-4",
                "data": {},
            },
            {
                "event": "on_tool_end",
                "name": tool_name,
                "run_id": "r-4",
                "data": {"output": tool_message},
            },
        ]

        captured = await self._drive_stream(fake_events)
        captured_dict = dict(captured)

        self.assertEqual(captured_dict.get("treasury.company_code"), "3000")
        self.assertEqual(captured_dict.get("treasury.deal_count"), "1")

    async def test_emits_no_treasury_attrs_when_tool_output_is_error_envelope(
        self,
    ) -> None:
        """Backend errors must not pollute treasury.* attributes."""
        error_output = json.dumps(
            {"error": {"message": "Backend timeout", "code": "504"}}
        )
        tool_name = "mcp_TreaFinMCP_V2_list_Financial_Transaction"
        fake_events = [
            {
                "event": "on_tool_start",
                "name": tool_name,
                "run_id": "r-5",
                "data": {},
            },
            {
                "event": "on_tool_end",
                "name": tool_name,
                "run_id": "r-5",
                "data": {"output": error_output},
            },
        ]

        captured = await self._drive_stream(fake_events)
        treasury_keys = [k for k, _ in captured if k.startswith("treasury.")]
        self.assertEqual(treasury_keys, [])


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
