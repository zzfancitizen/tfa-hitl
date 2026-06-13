from __future__ import annotations

import json
import logging

from langchain_core.messages import ToolMessage  # noqa: TCH002, F811

from app.proposal.types import (
    ProposalDealAmountIncrease,
    ProposalDealPremature,
    ProposalDetailAmountIncrease,
    ProposalDetailPremature,
    ProposalResponse,
)
from app.proposal.utils.mcp_backend import _FIELD_MAP, _format_odata_date

logger = logging.getLogger(__name__)

_MCP_TOOL_NAME_PREFIX = "mcp_TreaFinMCP_V2_"
_MCP_LIST_TOOL_SUFFIX = "list_Financial_Transaction"
_DATE_FIELDS = frozenset({"startTerm", "endTerm"})


def _is_proposal_list_tool(name: str | None) -> bool:
    if not name:
        return False
    return name.startswith(_MCP_TOOL_NAME_PREFIX) and name.endswith(
        _MCP_LIST_TOOL_SUFFIX
    )


def _transform_odata_record(
    raw: dict[str, object], item_index: int
) -> dict[str, str | int]:
    deal: dict[str, str | int] = {"item": item_index}
    for sap_field, business_field in _FIELD_MAP.items():
        raw_value = raw.get(sap_field, "")
        if business_field in _DATE_FIELDS:
            deal[business_field] = _format_odata_date(raw_value)
        else:
            deal[business_field] = (
                str(raw_value) if raw_value is not None and raw_value != "" else ""
            )
    return deal


def _extract_deals_from_mcp_result(
    messages: list[object],
) -> list[dict[str, str | int]] | None:
    """Find the most recent successful MCP list tool call and return its
    transformed deal records. Returns None when no such tool was called."""
    deals: list[dict[str, str | int]] | None = None
    for msg in messages:
        if not isinstance(msg, ToolMessage):
            continue
        if not _is_proposal_list_tool(getattr(msg, "name", None)):
            continue
        content = getattr(msg, "content", "")
        try:
            parsed = json.loads(content)
        except (json.JSONDecodeError, TypeError):
            continue
        d_block = parsed.get("d") if isinstance(parsed, dict) else None
        if not isinstance(d_block, dict):
            continue
        results = d_block.get("results", [])
        if not isinstance(results, list):
            continue
        deals = [
            _transform_odata_record(record, index + 1)
            for index, record in enumerate(results)
            if isinstance(record, dict)
        ]
    return deals


def build_proposal_response(
    *,
    deals: list[dict[str, object]],
    increase_amount: str,
    payment_date: str,
    structured: ProposalResponse,
) -> str:
    items: list[ProposalDealAmountIncrease] = []
    for raw_deal in deals:
        if not isinstance(raw_deal, dict):
            continue
        try:
            items.append(
                ProposalDealAmountIncrease(
                    item=raw_deal.get("item", len(items) + 1),
                    companyCode=raw_deal.get("companyCode", ""),
                    companyCodeName=raw_deal.get("companyCodeName", ""),
                    financialTransactionNumber=raw_deal.get(
                        "financialTransactionNumber", ""
                    ),
                    counterparty=raw_deal.get("counterparty", ""),
                    counterpartyName=raw_deal.get("counterpartyName", ""),
                    startTerm=raw_deal.get("startTerm", ""),
                    endTerm=raw_deal.get("endTerm", ""),
                    percentageRate=raw_deal.get("percentageRate", ""),
                    interestMarkupMarkdownValue=raw_deal.get(
                        "interestMarkupMarkdownValue", ""
                    ),
                    interestReference=raw_deal.get("interestReference", ""),
                    estimatedInterestRate=raw_deal.get("estimatedInterestRate", ""),
                    interestCategory=raw_deal.get("interestCategory", ""),
                    interestCategoryName=raw_deal.get("interestCategoryName", ""),
                    amountInTransactionCurrency=raw_deal.get(
                        "amountInTransactionCurrency", ""
                    ),
                    nominalAmountCurrency=raw_deal.get("nominalAmountCurrency", ""),
                    increaseAmount=increase_amount,
                    paymentDate=payment_date,
                )
            )
        except (ValueError, TypeError):
            logger.warning(
                "response_builder.invalid_deal",
                extra={"deal": str(raw_deal)[:200]},
            )
            continue

    detail = ProposalDetailAmountIncrease(
        amountIncreaseDeals=items,
        increaseAmount=increase_amount,
        paymentDate=payment_date,
    )
    response = ProposalResponse(
        status=structured.status,
        proposalCase=structured.proposalCase,
        proposalDetail=detail,
        message=structured.message,
        ui_intent=structured.ui_intent,
    )
    return response.model_dump_json()


def build_fallback_response(llm_text: str) -> str:
    return json.dumps(
        {
            "status": "error",
            "proposalCase": "out_of_scope",
            "message": llm_text,
            "ui_intent": "message_only",
        }
    )


def build_premature_proposal_response(
    *,
    deals: list[dict[str, object]],
    structured: ProposalResponse,
) -> str:
    items: list[ProposalDealPremature] = []
    for raw_deal in deals:
        if not isinstance(raw_deal, dict):
            continue
        try:
            items.append(
                ProposalDealPremature(
                    item=raw_deal.get("item", len(items) + 1),
                    companyCode=raw_deal.get("companyCode", ""),
                    companyCodeName=raw_deal.get("companyCodeName", ""),
                    financialTransactionNumber=raw_deal.get(
                        "financialTransactionNumber", ""
                    ),
                    counterparty=raw_deal.get("counterparty", ""),
                    counterpartyName=raw_deal.get("counterpartyName", ""),
                    startTerm=raw_deal.get("startTerm", ""),
                    endTerm=raw_deal.get("endTerm", ""),
                    percentageRate=raw_deal.get("percentageRate", ""),
                    interestMarkupMarkdownValue=raw_deal.get(
                        "interestMarkupMarkdownValue", ""
                    ),
                    interestReference=raw_deal.get("interestReference", ""),
                    estimatedInterestRate=raw_deal.get("estimatedInterestRate", ""),
                    interestCategory=raw_deal.get("interestCategory", ""),
                    interestCategoryName=raw_deal.get("interestCategoryName", ""),
                    amountInTransactionCurrency=raw_deal.get(
                        "amountInTransactionCurrency", ""
                    ),
                    nominalAmountCurrency=raw_deal.get("nominalAmountCurrency", ""),
                )
            )
        except (ValueError, TypeError):
            logger.warning(
                "response_builder.invalid_premature_deal",
                extra={"deal": str(raw_deal)[:200]},
            )
            continue

    detail = ProposalDetailPremature(prematureDeals=items)
    response = ProposalResponse(
        status=structured.status,
        proposalCase=structured.proposalCase,
        proposalDetail=detail,
        message=structured.message,
        ui_intent=structured.ui_intent,
    )
    return response.model_dump_json()
