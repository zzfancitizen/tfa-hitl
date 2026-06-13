from __future__ import annotations

import unittest
from unittest.mock import MagicMock

from app.common.types import CaseContext


class FormatCaseContextPreambleTests(unittest.TestCase):
    def test_empty_context_returns_empty_string(self) -> None:
        from app.core.prompt_utils import format_case_context_preamble

        result = format_case_context_preamble(CaseContext())
        self.assertEqual(result, "")

    def test_partial_fields_only_includes_non_empty(self) -> None:
        from app.core.prompt_utils import format_case_context_preamble

        ctx = CaseContext(fields={"company_code": "1000", "currency_code": "EUR"})
        result = format_case_context_preamble(ctx)

        self.assertIn("[Case Context]", result)
        self.assertIn("company_code: 1000", result)
        self.assertIn("currency_code: EUR", result)

    def test_all_fields_populated(self) -> None:
        from app.core.prompt_utils import format_case_context_preamble

        ctx = CaseContext(
            fields={
                "case_type": "amount_increase",
                "company_code": "1000",
                "product_type": "loan",
                "currency_code": "EUR",
                "increase_amount": "500000.00",
                "payment_date": "2026-06-01",
                "counterparty": "ACME Corp",
                "transaction_type": "fixed",
                "financial_transaction_number": "FT-001",
                "percentage_rate": "3.5",
            }
        )
        result = format_case_context_preamble(ctx)

        self.assertIn("[Case Context]", result)
        self.assertIn("case_type: amount_increase", result)
        self.assertIn("company_code: 1000", result)
        self.assertIn("product_type: loan", result)
        self.assertIn("currency_code: EUR", result)
        self.assertIn("increase_amount: 500000.00", result)
        self.assertIn("payment_date: 2026-06-01", result)
        self.assertIn("counterparty: ACME Corp", result)
        self.assertIn("transaction_type: fixed", result)
        self.assertIn("financial_transaction_number: FT-001", result)
        self.assertIn("percentage_rate: 3.5", result)

    def test_single_field_produces_header_and_one_line(self) -> None:
        from app.core.prompt_utils import format_case_context_preamble

        ctx = CaseContext(fields={"increase_amount": "500000.00"})
        result = format_case_context_preamble(ctx)

        lines = result.strip().split("\n")
        self.assertEqual(lines[0], "[Case Context]")
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[1], "increase_amount: 500000.00")

    def test_empty_string_values_are_excluded(self) -> None:
        from app.core.prompt_utils import format_case_context_preamble

        ctx = CaseContext(fields={"company_code": "1000", "empty_key": ""})
        result = format_case_context_preamble(ctx)

        self.assertIn("company_code: 1000", result)
        self.assertNotIn("empty_key", result)


class FormatToolSummariesTests(unittest.TestCase):
    def test_empty_tools_returns_empty_string(self) -> None:
        from app.core.prompt_utils import format_tool_summaries

        self.assertEqual(format_tool_summaries(()), "")

    def test_formats_tool_name_and_description(self) -> None:
        from app.core.prompt_utils import format_tool_summaries

        tool = MagicMock()
        tool.name = "fetch_deals"
        tool.description = "Fetches treasury deals from SAP"

        result = format_tool_summaries((tool,))

        self.assertIn("fetch_deals", result)
        self.assertIn("Fetches treasury deals from SAP", result)

    def test_multiple_tools_listed(self) -> None:
        from app.core.prompt_utils import format_tool_summaries

        tool_a = MagicMock()
        tool_a.name = "tool_a"
        tool_a.description = "desc a"
        tool_b = MagicMock()
        tool_b.name = "tool_b"
        tool_b.description = "desc b"

        result = format_tool_summaries((tool_a, tool_b))

        self.assertIn("tool_a", result)
        self.assertIn("tool_b", result)
        self.assertIn("Available tools:", result)

    def test_starts_with_available_tools_header(self) -> None:
        from app.core.prompt_utils import format_tool_summaries

        tool = MagicMock()
        tool.name = "my_tool"
        tool.description = "does things"

        result = format_tool_summaries((tool,))

        self.assertTrue(result.startswith("Available tools:"))


class BuildCachedSystemMessageTests(unittest.TestCase):
    def test_returns_system_message_with_cache_control(self) -> None:
        from langchain_core.messages import SystemMessage

        from app.core.prompt_utils import build_cached_system_message

        msg = build_cached_system_message("You are a helpful assistant.")
        self.assertIsInstance(msg, SystemMessage)
        self.assertIsInstance(msg.content, list)
        self.assertEqual(len(msg.content), 1)
        block = msg.content[0]
        self.assertEqual(block["type"], "text")
        self.assertEqual(block["text"], "You are a helpful assistant.")
        self.assertEqual(block["cache_control"], {"type": "ephemeral"})

    def test_preserves_full_prompt_text(self) -> None:
        from app.core.prompt_utils import build_cached_system_message

        long_text = "System instructions. " * 100
        msg = build_cached_system_message(long_text)
        self.assertEqual(msg.content[0]["text"], long_text)

    def test_empty_string_still_produces_cached_block(self) -> None:
        from app.core.prompt_utils import build_cached_system_message

        msg = build_cached_system_message("")
        self.assertEqual(msg.content[0]["text"], "")
        self.assertIn("cache_control", msg.content[0])


if __name__ == "__main__":
    unittest.main()
