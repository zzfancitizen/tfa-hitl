from __future__ import annotations

import asyncio
import json
import unittest

from langchain_core.tools import BaseTool


class UpdateCaseContextToolTests(unittest.TestCase):
    def _make_tool(
        self,
        *,
        initial_context: object | None = None,
    ) -> tuple[BaseTool, list[object]]:
        from app.common.types import CaseContext
        from app.supervisor.tools.context_tools import create_update_case_context_tool

        captured: list[CaseContext | None] = [initial_context]

        def setter(ctx: CaseContext) -> None:
            captured[0] = ctx

        tool = create_update_case_context_tool(
            context_getter=lambda: captured[0],
            context_setter=setter,
        )
        return tool, captured

    def test_tool_is_base_tool(self) -> None:
        tool, _ = self._make_tool()
        self.assertIsInstance(tool, BaseTool)

    def test_tool_name(self) -> None:
        tool, _ = self._make_tool()
        self.assertEqual(tool.name, "update_case_context")

    def test_updates_empty_context(self) -> None:
        tool, captured = self._make_tool()
        result = asyncio.run(
            tool.ainvoke(
                {"updates": {"company_code": "1000", "case_type": "amount_increase"}}
            )
        )
        self.assertIn("updated", result.lower())
        ctx = captured[0]
        self.assertEqual(ctx.fields["company_code"], "1000")
        self.assertEqual(ctx.fields["case_type"], "amount_increase")

    def test_merges_with_existing_context(self) -> None:
        from app.common.types import CaseContext

        existing = CaseContext(
            fields={"company_code": "1000", "case_type": "amount_increase"}
        )
        tool, captured = self._make_tool(initial_context=existing)
        asyncio.run(
            tool.ainvoke(
                {
                    "updates": {
                        "increase_amount": "500000.00",
                        "payment_date": "2026-06-01",
                    }
                }
            )
        )
        ctx = captured[0]
        self.assertEqual(ctx.fields["company_code"], "1000")
        self.assertEqual(ctx.fields["increase_amount"], "500000.00")
        self.assertEqual(ctx.fields["payment_date"], "2026-06-01")

    def test_does_not_overwrite_with_empty_strings(self) -> None:
        from app.common.types import CaseContext

        existing = CaseContext(
            fields={"company_code": "1000", "increase_amount": "500000.00"}
        )
        tool, captured = self._make_tool(initial_context=existing)
        asyncio.run(
            tool.ainvoke({"updates": {"currency_code": "EUR", "empty_key": ""}})
        )
        ctx = captured[0]
        self.assertEqual(ctx.fields["company_code"], "1000")
        self.assertEqual(ctx.fields["increase_amount"], "500000.00")
        self.assertEqual(ctx.fields["currency_code"], "EUR")
        self.assertNotIn("empty_key", ctx.fields)

    def test_returns_json_summary(self) -> None:
        tool, _ = self._make_tool()
        result = asyncio.run(tool.ainvoke({"updates": {"company_code": "2000"}}))
        parsed = json.loads(result)
        self.assertIn("case_context", parsed)
        self.assertEqual(parsed["case_context"]["company_code"], "2000")

    def test_accepts_arbitrary_keys(self) -> None:
        tool, captured = self._make_tool()
        asyncio.run(
            tool.ainvoke(
                {
                    "updates": {
                        "startTerm": "2026-01-01",
                        "endTerm": "2027-01-01",
                        "amountInTransactionCurrency": "1000000.00",
                    }
                }
            )
        )
        ctx = captured[0]
        self.assertEqual(ctx.fields["startTerm"], "2026-01-01")
        self.assertEqual(ctx.fields["endTerm"], "2027-01-01")
        self.assertEqual(ctx.fields["amountInTransactionCurrency"], "1000000.00")

    def test_tool_schema_has_updates_param(self) -> None:
        tool, _ = self._make_tool()
        schema = tool.get_input_schema().model_json_schema()
        self.assertIn("updates", schema["properties"])
        updates_schema = schema["properties"]["updates"]
        self.assertEqual(updates_schema["type"], "object")
        self.assertEqual(
            updates_schema.get("additionalProperties", {}).get("type"), "string"
        )


if __name__ == "__main__":
    unittest.main()
