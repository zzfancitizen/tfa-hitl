from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock

import pytest


def _make_backend(return_value: object = None) -> MagicMock:
    backend = MagicMock()
    backend.fetch_instrument_details = AsyncMock(
        return_value=return_value
        or {"companyCode": "1010", "financialTransaction": "100000001"}
    )
    return backend


class TestCreateFetchInstrumentDetailsTool:
    def test_returns_tool_with_correct_name(self) -> None:
        from app.common.tools.fetch_instrument_details_tool import (
            create_fetch_instrument_details_tool,
        )

        tool = create_fetch_instrument_details_tool(_make_backend())
        assert tool.name == "fetch_instrument_details"

    @pytest.mark.asyncio
    async def test_successful_call_returns_json_string(self) -> None:
        from app.common.tools.fetch_instrument_details_tool import (
            create_fetch_instrument_details_tool,
        )

        payload = {
            "companyCode": "1010",
            "financialTransaction": "100000001",
            "amount": "50000.00",
        }
        tool = create_fetch_instrument_details_tool(_make_backend(return_value=payload))

        result = await tool.ainvoke(
            {
                "company_code": "1010",
                "financial_transaction": "100000001",
            }
        )

        parsed = json.loads(result)
        assert parsed["companyCode"] == "1010"
        assert parsed["financialTransaction"] == "100000001"

    @pytest.mark.asyncio
    async def test_missing_company_code_returns_error_message(self) -> None:
        from app.common.tools.fetch_instrument_details_tool import (
            create_fetch_instrument_details_tool,
        )

        tool = create_fetch_instrument_details_tool(_make_backend())

        result = await tool.ainvoke(
            {
                "company_code": "",
                "financial_transaction": "100000001",
            }
        )

        assert "Error" in result
        assert "company_code" in result

    @pytest.mark.asyncio
    async def test_missing_financial_transaction_returns_error_message(self) -> None:
        from app.common.tools.fetch_instrument_details_tool import (
            create_fetch_instrument_details_tool,
        )

        tool = create_fetch_instrument_details_tool(_make_backend())

        result = await tool.ainvoke(
            {
                "company_code": "1010",
                "financial_transaction": "",
            }
        )

        assert "Error" in result
        assert "financial_transaction" in result

    @pytest.mark.asyncio
    async def test_enforcer_check_called_when_provided(self) -> None:
        from app.common.tools.fetch_instrument_details_tool import (
            create_fetch_instrument_details_tool,
        )

        enforcer = MagicMock()
        tool = create_fetch_instrument_details_tool(_make_backend(), enforcer=enforcer)

        await tool.ainvoke(
            {
                "company_code": "1010",
                "financial_transaction": "100000001",
            }
        )

        enforcer.check_company_code.assert_called_once_with("1010")

    @pytest.mark.asyncio
    async def test_optional_key_date_passed_to_backend(self) -> None:
        from app.common.tools.fetch_instrument_details_tool import (
            create_fetch_instrument_details_tool,
        )

        backend = _make_backend()
        tool = create_fetch_instrument_details_tool(backend)

        await tool.ainvoke(
            {
                "company_code": "1010",
                "financial_transaction": "100000001",
                "key_date": "2026-04-15",
            }
        )

        backend.fetch_instrument_details.assert_called_once_with(
            company_code="1010",
            financial_transaction="100000001",
            key_date="2026-04-15",
        )

    @pytest.mark.asyncio
    async def test_backend_exception_returns_error_string(self) -> None:
        from app.common.tools.fetch_instrument_details_tool import (
            create_fetch_instrument_details_tool,
        )

        backend = _make_backend()
        backend.fetch_instrument_details = AsyncMock(
            side_effect=RuntimeError("service unavailable")
        )
        tool = create_fetch_instrument_details_tool(backend)

        result = await tool.ainvoke(
            {
                "company_code": "1010",
                "financial_transaction": "100000001",
            }
        )

        assert "Error" in result
        assert "service unavailable" in result
