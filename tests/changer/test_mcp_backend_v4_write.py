from __future__ import annotations

import json
from unittest.mock import AsyncMock

import pytest

from app.changer.utils.mcp_backend import McpChangerBackend
from app.providers.mcp.client import McpClient
from app.providers.mcp.errors import McpToolError


def _existing_main_flow_response() -> str:
    """V4 get_InterestRateInstrument_Details response with a single
    main_flow record matching the deal 1010/1000000000018 smoke template
    (LocalCurrency=EUR)."""
    return json.dumps(
        {
            "CompanyCode": "1010",
            "FinancialTransaction": "1000000000018",
            "_MainFlow": [
                {
                    "FinTransFlowType": "1100",
                    "FinTransFlowPaymentDate": "2026-01-07",
                    "FinTransFlowPaytAmt": 10000,
                    "FinTransFlowPaytAmtCrcy": "EUR",
                    "FinTransFlowPositionAmount": 0,
                    "FinTransFlwPosAmtCrcy": "",
                    "FinTransFlowInLoclCrcyPaytAmt": 0,
                    "LocalCurrency": "EUR",
                    "FinTransFlowLoclCrcyCnvrsnRate": 0,
                    "FinTransFlowNomAmt": 10000,
                    "FinTransFlowNomAmtCrcy": "EUR",
                    "FinTransFlowCalculationDate": "2026-01-07",
                    "FinTransPaytRateInPercent": 100,
                }
            ],
        }
    )


def _empty_main_flow_response() -> str:
    return json.dumps(
        {
            "CompanyCode": "1010",
            "FinancialTransaction": "1000000000018",
            "_MainFlow": [],
        }
    )


def _create_main_flow_success_response() -> str:
    return json.dumps({"status": "201", "message": "Main flow created"})


class TestChangeAmountIncreaseV4Path:
    """Stage 4: change_amount_increase migrates from V2 createMainFlow
    (CSRF + cookie) to V4 create_MainFlow (no CSRF). Backend reads
    existing main_flow as a template, applies the 8 hard-coded business
    rules, and posts to V4.
    """

    def _make_backend(
        self,
        *,
        v4_read_text: str | None = None,
        v4_create_text: str | None = None,
    ) -> tuple[McpChangerBackend, AsyncMock]:
        client = AsyncMock(spec=McpClient)

        async def _call(tool_name: str, args: dict[str, object]) -> str:
            if tool_name == "get_InterestRateInstrument_Details":
                return v4_read_text or _existing_main_flow_response()
            if tool_name == "create_MainFlow":
                return v4_create_text or _create_main_flow_success_response()
            raise AssertionError(f"unexpected V4 tool call: {tool_name}")

        client.call_tool.side_effect = _call

        backend = McpChangerBackend(mcp_client=client)
        return backend, client

    @pytest.mark.asyncio
    async def test_calls_v4_read_then_v4_create(self) -> None:
        backend, client = self._make_backend()

        await backend.change_amount_increase(
            case="amount_increase",
            company_code="1010",
            financial_transaction="1000000000018",
            flow_type="1100",
            increase_amount="500.00",
            currency_code="EUR",
            payment_date="2026-06-01",
        )

        # V4 client must be called twice: read then create
        assert client.call_tool.call_count == 2
        first_call = client.call_tool.call_args_list[0]
        second_call = client.call_tool.call_args_list[1]
        assert first_call.args[0] == "get_InterestRateInstrument_Details"
        assert second_call.args[0] == "create_MainFlow"

    @pytest.mark.asyncio
    async def test_v4_create_body_contains_eight_rule_fields(self) -> None:
        backend, client = self._make_backend()

        await backend.change_amount_increase(
            case="amount_increase",
            company_code="1010",
            financial_transaction="1000000000018",
            flow_type="1100",
            increase_amount="500.00",
            currency_code="EUR",
            payment_date="2026-06-01",
        )

        create_args = client.call_tool.call_args_list[1].args[1]

        # Identification
        assert create_args["companycode"] == "1010"
        assert create_args["financialtransaction"] == "1000000000018"
        # User-supplied
        assert create_args["fintransflowtype"] == "1100"
        assert create_args["fintransflowpaytamt"] == 500.00
        assert create_args["fintransflowpaytamtcrcy"] == "EUR"
        assert create_args["fintransflowpaymentdate"] == "2026-06-01"
        assert create_args["fintransflowcalculationdate"] == "2026-06-01"
        # 8 business rules
        assert create_args["fintransflownomamt"] == 500.00
        assert create_args["fintransflownomamtcrcy"] == "EUR"
        assert create_args["fintransflowpositionamount"] == 500.00
        assert create_args["fintransflwposamtcrcy"] == "EUR"
        assert create_args["fintransflowinloclcrcypaytamt"] == 500.00
        assert create_args["fintransflowloclcrcycnvrsnrate"] == 1
        assert create_args["fintranspaytrateinpercent"] == 100
        # localcurrency from template
        assert create_args["localcurrency"] == "EUR"

    @pytest.mark.asyncio
    async def test_returns_success_envelope(self) -> None:
        backend, _ = self._make_backend()

        result = await backend.change_amount_increase(
            case="amount_increase",
            company_code="1010",
            financial_transaction="1000000000018",
            flow_type="1100",
            increase_amount="500.00",
            currency_code="EUR",
            payment_date="2026-06-01",
        )

        assert result["company_code"] == "1010"
        assert result["financial_transaction"] == "1000000000018"
        assert "status" in result
        assert "message" in result

    @pytest.mark.asyncio
    async def test_empty_main_flow_raises_McpToolError(self) -> None:
        backend, _ = self._make_backend(
            v4_read_text=_empty_main_flow_response(),
        )

        with pytest.raises(McpToolError) as exc_info:
            await backend.change_amount_increase(
                case="amount_increase",
                company_code="1010",
                financial_transaction="1000000000018",
                flow_type="1100",
                increase_amount="500.00",
                currency_code="EUR",
                payment_date="2026-06-01",
            )

        assert "get_InterestRateInstrument_Details" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_currency_mismatch_raises_value_error(self) -> None:
        # Template says LocalCurrency=USD, user requests EUR — backend rejects
        usd_template = json.dumps(
            {
                "CompanyCode": "1010",
                "FinancialTransaction": "1000000000018",
                "_MainFlow": [
                    {
                        "LocalCurrency": "USD",
                        "FinTransFlowPaytAmtCrcy": "USD",
                    }
                ],
            }
        )
        backend, _ = self._make_backend(v4_read_text=usd_template)

        with pytest.raises(ValueError, match="(?i)localcurrency"):
            await backend.change_amount_increase(
                case="amount_increase",
                company_code="1010",
                financial_transaction="1000000000018",
                flow_type="1100",
                increase_amount="500.00",
                currency_code="EUR",
                payment_date="2026-06-01",
            )


class TestChangeAmountDecreaseV4Path:
    """Stage 4: change_amount_decrease (used by premature payment) follows
    the same V4 read-then-write contract as amount_increase."""

    def _make_backend(self) -> tuple[McpChangerBackend, AsyncMock]:
        client = AsyncMock(spec=McpClient)

        async def _call(tool_name: str, args: dict[str, object]) -> str:
            if tool_name == "get_InterestRateInstrument_Details":
                return _existing_main_flow_response()
            if tool_name == "create_MainFlow":
                return _create_main_flow_success_response()
            raise AssertionError(f"unexpected V4 tool call: {tool_name}")

        client.call_tool.side_effect = _call

        backend = McpChangerBackend(mcp_client=client)
        return backend, client

    @pytest.mark.asyncio
    async def test_uses_v4_read_then_create_path(self) -> None:
        backend, client = self._make_backend()

        await backend.change_amount_decrease(
            case="premature",
            company_code="1010",
            financial_transaction="1000000000018",
            flow_type="1200",
            decrease_amount="100.00",
            currency_code="EUR",
            payment_date="2026-06-01",
        )

        assert client.call_tool.call_count == 2
        assert (
            client.call_tool.call_args_list[0].args[0]
            == "get_InterestRateInstrument_Details"
        )
        assert client.call_tool.call_args_list[1].args[0] == "create_MainFlow"

    @pytest.mark.asyncio
    async def test_decrease_amount_propagates_to_body(self) -> None:
        backend, client = self._make_backend()

        await backend.change_amount_decrease(
            case="premature",
            company_code="1010",
            financial_transaction="1000000000018",
            flow_type="1200",
            decrease_amount="100.00",
            currency_code="EUR",
            payment_date="2026-06-01",
        )

        create_args = client.call_tool.call_args_list[1].args[1]
        assert create_args["fintransflowpaytamt"] == 100.00
        assert create_args["fintransflowtype"] == "1200"


class TestTerminateInstrumentV4Path:
    """Stage 6: terminate_instrument migrated from V2 (CSRF + cookie +
    V2 terminateInstrument) to V4 action_Terminate. Backend reads the
    instrument entity to get its @odata.etag, then calls action_Terminate
    with the ETag in the if_match parameter (V4 enforces optimistic
    concurrency on bound actions; smoke proved HTTP 428 without if_match).
    """

    def _make_backend(
        self,
        *,
        v4_read_text: str | None = None,
        v4_terminate_text: str | None = None,
    ) -> tuple[McpChangerBackend, AsyncMock]:
        client = AsyncMock(spec=McpClient)

        async def _call(tool_name: str, args: dict[str, object]) -> str:
            if tool_name == "get_InterestRateInstrument_Details":
                return v4_read_text or json.dumps(
                    {
                        "@odata.etag": 'W/"SADL-303030~053000"',
                        "CompanyCode": "1010",
                        "FinancialTransaction": "1000000000018",
                    }
                )
            if tool_name == "action_Terminate":
                return v4_terminate_text or json.dumps(
                    {
                        "value": {
                            "@odata.etag": 'W/"SADL-303030~063030"',
                            "FinancialInstrumentActivity": "3",
                        }
                    }
                )
            raise AssertionError(f"unexpected V4 tool call: {tool_name}")

        client.call_tool.side_effect = _call

        backend = McpChangerBackend(mcp_client=client)
        return backend, client

    @pytest.mark.asyncio
    async def test_calls_v4_read_then_action_terminate(self) -> None:
        backend, client = self._make_backend()

        await backend.terminate_instrument(
            case="premature",
            company_code="1010",
            financial_transaction="1000000000018",
            termination_date="2026-06-01",
        )

        assert client.call_tool.call_count == 2
        first_call = client.call_tool.call_args_list[0]
        second_call = client.call_tool.call_args_list[1]
        assert first_call.args[0] == "get_InterestRateInstrument_Details"
        assert second_call.args[0] == "action_Terminate"

    @pytest.mark.asyncio
    async def test_passes_termination_date_and_if_match_to_action(self) -> None:
        backend, client = self._make_backend()

        await backend.terminate_instrument(
            case="premature",
            company_code="1010",
            financial_transaction="1000000000018",
            termination_date="2026-06-01",
        )

        terminate_args = client.call_tool.call_args_list[1].args[1]
        assert terminate_args["companycode"] == "1010"
        assert terminate_args["financialtransaction"] == "1000000000018"
        assert terminate_args["fintransactionterminationdate"] == "2026-06-01"
        assert terminate_args["if_match"] == 'W/"SADL-303030~053000"'

    @pytest.mark.asyncio
    async def test_raises_when_etag_missing(self) -> None:
        no_etag_response = json.dumps(
            {
                "CompanyCode": "1010",
                "FinancialTransaction": "1000000000018",
            }
        )
        backend, _ = self._make_backend(v4_read_text=no_etag_response)

        with pytest.raises(McpToolError) as exc_info:
            await backend.terminate_instrument(
                case="premature",
                company_code="1010",
                financial_transaction="1000000000018",
                termination_date="2026-06-01",
            )

        assert "ETag" in str(exc_info.value)
        assert "get_InterestRateInstrument_Details" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_returns_success_envelope(self) -> None:
        backend, _ = self._make_backend()

        result = await backend.terminate_instrument(
            case="premature",
            company_code="1010",
            financial_transaction="1000000000018",
            termination_date="2026-06-01",
        )

        assert result["company_code"] == "1010"
        assert result["financial_transaction"] == "1000000000018"
        assert "status" in result
        assert "message" in result
