from __future__ import annotations

import json
import unittest
from unittest.mock import AsyncMock, MagicMock


class FetchInstrumentDetailsToolTests(unittest.IsolatedAsyncioTestCase):
    def _make_tool(self):
        from app.common.backend import StubInstrumentReadBackend
        from app.changer.tools import create_fetch_instrument_details_tool

        return create_fetch_instrument_details_tool(StubInstrumentReadBackend())

    async def test_returns_json_string(self) -> None:
        tool = self._make_tool()
        result = await tool.ainvoke(
            {"company_code": "1000", "financial_transaction": "FT-001"}
        )
        self.assertIsInstance(result, str)

    async def test_result_is_parseable(self) -> None:
        tool = self._make_tool()
        result = await tool.ainvoke(
            {"company_code": "1000", "financial_transaction": "FT-001"}
        )
        parsed = json.loads(result)
        self.assertIsInstance(parsed, list)

    def test_is_base_tool_instance(self) -> None:
        from langchain_core.tools import BaseTool

        tool = self._make_tool()
        self.assertIsInstance(tool, BaseTool)

    def test_schema_has_params(self) -> None:
        tool = self._make_tool()
        schema = tool.get_input_schema().model_json_schema()
        props = schema.get("properties", {})
        expected = {"company_code", "financial_transaction"}
        self.assertTrue(expected.issubset(set(props.keys())))

    def test_has_handle_tool_error(self) -> None:
        tool = self._make_tool()
        self.assertTrue(
            tool.handle_tool_error,
            "fetch_instrument_details must have handle_tool_error=True",
        )


class ToolErrorHandlingTests(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def _make_failing_backend():
        backend = MagicMock()
        backend.fetch_instrument_details = AsyncMock(
            side_effect=RuntimeError("Instrument not found")
        )
        return backend

    async def test_error_returns_string(self) -> None:
        from app.changer.tools import create_fetch_instrument_details_tool

        backend = self._make_failing_backend()
        tool = create_fetch_instrument_details_tool(backend)
        result = await tool.ainvoke(
            {"company_code": "1000", "financial_transaction": "FT-001"}
        )
        self.assertIn("Error", result)
        self.assertIn("Instrument not found", result)

    async def test_error_starts_with_error_prefix(self) -> None:
        from app.changer.tools import create_fetch_instrument_details_tool

        backend = self._make_failing_backend()
        tool = create_fetch_instrument_details_tool(backend)
        result = await tool.ainvoke(
            {"company_code": "1000", "financial_transaction": "FT-001"}
        )
        self.assertTrue(result.startswith("Error:"))


class EmptyParameterValidationTests(unittest.IsolatedAsyncioTestCase):
    def _make_tool(self):
        from app.changer.backend import StubChangerBackend
        from app.changer.tools import create_fetch_instrument_details_tool

        return create_fetch_instrument_details_tool(StubChangerBackend())

    async def test_empty_company_code_returns_error(self) -> None:
        tool = self._make_tool()
        result = await tool.ainvoke(
            {"company_code": "", "financial_transaction": "FT-001"}
        )
        self.assertIn("Missing required parameters", result)
        self.assertIn("company_code", result)

    async def test_whitespace_company_code_returns_error(self) -> None:
        tool = self._make_tool()
        result = await tool.ainvoke(
            {"company_code": "  ", "financial_transaction": "FT-001"}
        )
        self.assertIn("Missing required parameters", result)
        self.assertIn("company_code", result)

    async def test_empty_financial_transaction_returns_error(self) -> None:
        tool = self._make_tool()
        result = await tool.ainvoke(
            {"company_code": "1000", "financial_transaction": ""}
        )
        self.assertIn("Missing required parameters", result)
        self.assertIn("financial_transaction", result)

    async def test_both_empty_returns_both_in_error(self) -> None:
        tool = self._make_tool()
        result = await tool.ainvoke({"company_code": "", "financial_transaction": ""})
        self.assertIn("company_code", result)
        self.assertIn("financial_transaction", result)


if __name__ == "__main__":
    unittest.main()
