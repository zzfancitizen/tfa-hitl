from __future__ import annotations

import json
import logging

from app.providers.mcp.client import McpClient
from app.providers.mcp.errors import McpToolError

from app.changer.utils.mcp_body import build_create_main_flow_v4_body

logger = logging.getLogger(__name__)

# V4 write tools.
_TOOL_V4_GET_DETAILS = "get_InterestRateInstrument_Details"
_TOOL_V4_CREATE_MAIN_FLOW = "create_MainFlow"
_TOOL_V4_ACTION_TERMINATE = "action_Terminate"

# V4 read selects only the fields the 8-rule body builder needs as a
# template (LocalCurrency + the existing main_flow numeric/currency fields).
_V4_TEMPLATE_SELECT = "CompanyCode,FinancialTransaction"
_V4_TEMPLATE_EXPAND = "_MainFlow"


def _parse_json_response(response_text: str, *, tool_name: str) -> dict[str, object]:
    try:
        return json.loads(response_text)
    except (json.JSONDecodeError, TypeError) as exc:
        raise McpToolError(
            tool_name=tool_name,
            detail=f"invalid JSON in MCP response: {exc}",
        ) from exc


class McpChangerBackend:
    """Changer backend over MCP, V4-only.

    Write paths (change_amount_increase / change_amount_decrease) call V4
    ``create_MainFlow`` with the read-then-write pattern: fetch the
    existing _MainFlow record, apply the 8 hard-coded business rules,
    post the body without CSRF.

    Termination follows the same read-then-write shape: read the
    instrument entity to obtain its ``@odata.etag``, then call V4
    ``action_Terminate`` with that ETag in the ``if_match`` parameter
    (V4 enforces optimistic concurrency on bound actions; smoke proved
    HTTP 428 without ``if_match``).
    """

    def __init__(self, *, mcp_client: McpClient) -> None:
        self._client = mcp_client

    async def _fetch_main_flow_template_v4(
        self,
        *,
        company_code: str,
        financial_transaction: str,
    ) -> dict[str, object]:
        """Read the existing _MainFlow record via V4 to seed the 8-rule body.

        Raises ``McpToolError`` if the deal has no main_flow (deals always
        have ≥ 1 main_flow per business rule, so this is a real failure).
        """
        response_text = await self._client.call_tool(
            _TOOL_V4_GET_DETAILS,
            {
                "companycode": company_code,
                "financialtransaction": financial_transaction,
                "expand": _V4_TEMPLATE_EXPAND,
            },
        )
        raw = _parse_json_response(response_text, tool_name=_TOOL_V4_GET_DETAILS)
        main_flows = raw.get("_MainFlow")
        if not isinstance(main_flows, list) or not main_flows:
            raise McpToolError(
                tool_name=_TOOL_V4_GET_DETAILS,
                detail="no main_flow returned for read-then-write template",
            )
        first = main_flows[0]
        if not isinstance(first, dict):
            raise McpToolError(
                tool_name=_TOOL_V4_GET_DETAILS,
                detail="main_flow[0] is not a dict",
            )
        return first

    async def _fetch_entity_etag_v4(
        self,
        *,
        company_code: str,
        financial_transaction: str,
    ) -> str:
        """Read the instrument entity via V4 and return its ``@odata.etag``.

        V4 ``action_Terminate`` enforces optimistic concurrency control via
        the ``if_match`` parameter; without it the server responds HTTP 428
        Precondition Required (verified by Stage 6 smoke). This helper
        performs the lightweight read needed to obtain the ETag.

        Raises ``McpToolError`` when the response omits the ETag (a real
        anomaly per V4 OData spec).
        """
        response_text = await self._client.call_tool(
            _TOOL_V4_GET_DETAILS,
            {
                "companycode": company_code,
                "financialtransaction": financial_transaction,
            },
        )
        raw = _parse_json_response(response_text, tool_name=_TOOL_V4_GET_DETAILS)
        etag = raw.get("@odata.etag")
        if not isinstance(etag, str) or not etag:
            raise McpToolError(
                tool_name=_TOOL_V4_GET_DETAILS,
                detail="entity ETag missing from V4 read response",
            )
        return etag

    async def _execute_main_flow_write(
        self,
        *,
        case: str,
        company_code: str,
        financial_transaction: str,
        flow_type: str,
        payt_amt: str,
        currency_code: str,
        payment_date: str,
        log_event: str,
        default_message: str,
    ) -> dict[str, str]:
        """Shared body of change_amount_increase / change_amount_decrease.

        Both wrappers do the same V4 read-then-write: fetch the existing
        ``_MainFlow`` record, apply the 8 hard-coded business rules, post
        without CSRF. The only differences are the structured-log event
        name and the default message returned to callers.
        """
        logger.info(
            log_event,
            extra={"company_code": company_code, "case": case},
        )

        template = await self._fetch_main_flow_template_v4(
            company_code=company_code,
            financial_transaction=financial_transaction,
        )
        body = build_create_main_flow_v4_body(
            template_main_flow=template,
            flow_type=flow_type,
            payt_amt=payt_amt,
            payt_amt_crcy=currency_code,
            payment_date=payment_date,
        )
        body["companycode"] = company_code
        body["financialtransaction"] = financial_transaction

        response_text = await self._client.call_tool(
            _TOOL_V4_CREATE_MAIN_FLOW,
            body,
        )

        raw = _parse_json_response(response_text, tool_name=_TOOL_V4_CREATE_MAIN_FLOW)
        return {
            "status": str(raw.get("status", "201")),
            "message": str(raw.get("message", default_message)),
            "company_code": company_code,
            "financial_transaction": financial_transaction,
        }

    async def change_amount_increase(
        self,
        *,
        case: str,
        company_code: str,
        financial_transaction: str,
        flow_type: str,
        increase_amount: str,
        currency_code: str,
        payment_date: str,
    ) -> dict[str, str]:
        return await self._execute_main_flow_write(
            case=case,
            company_code=company_code,
            financial_transaction=financial_transaction,
            flow_type=flow_type,
            payt_amt=increase_amount,
            currency_code=currency_code,
            payment_date=payment_date,
            log_event="mcp_backend.change_amount_increase",
            default_message="Main flow created successfully",
        )

    async def change_amount_decrease(
        self,
        *,
        case: str,
        company_code: str,
        financial_transaction: str,
        flow_type: str,
        decrease_amount: str,
        currency_code: str,
        payment_date: str,
    ) -> dict[str, str]:
        return await self._execute_main_flow_write(
            case=case,
            company_code=company_code,
            financial_transaction=financial_transaction,
            flow_type=flow_type,
            payt_amt=decrease_amount,
            currency_code=currency_code,
            payment_date=payment_date,
            log_event="mcp_backend.change_amount_decrease",
            default_message="Repayment cash flow created successfully",
        )

    async def terminate_instrument(
        self,
        *,
        case: str,
        company_code: str,
        financial_transaction: str,
        termination_date: str,
    ) -> dict[str, str]:
        logger.info(
            "mcp_backend.terminate_instrument",
            extra={"company_code": company_code, "case": case},
        )

        etag = await self._fetch_entity_etag_v4(
            company_code=company_code,
            financial_transaction=financial_transaction,
        )

        response_text = await self._client.call_tool(
            _TOOL_V4_ACTION_TERMINATE,
            {
                "companycode": company_code,
                "financialtransaction": financial_transaction,
                "fintransactionterminationdate": termination_date,
                "if_match": etag,
            },
        )

        raw = _parse_json_response(response_text, tool_name=_TOOL_V4_ACTION_TERMINATE)
        return {
            "status": str(raw.get("status", "200")),
            "message": str(raw.get("message", "Instrument terminated successfully")),
            "company_code": company_code,
            "financial_transaction": financial_transaction,
        }
