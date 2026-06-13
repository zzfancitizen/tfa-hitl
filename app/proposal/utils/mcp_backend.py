"""MCP-side helpers for proposal data fetching.

Stage 1 of the SKILL-driven migration removed the active fetch_deals path
from this backend: the LLM now calls v2 MCP tools directly under SKILL
guidance and the response builder transforms ``d.results`` itself.

The constants and helpers below are KEPT for two reasons:

1. **Source of truth for SKILL references.** The OData filter templates,
   orderby strings, and field-mapping dictionary in this file are mirrored
   verbatim into ``app/proposal/skills/*/references/*.md``. When you edit
   one, edit the other.
2. **Response-builder helper reuse.** ``_FIELD_MAP`` and
   ``_format_odata_date`` are imported by ``app.proposal.response_builder``
   to rename SAP fields and convert OData ``/Date(...)/`` literals.

UPDATE: keep ``_FIELD_MAP``, ``_AMOUNT_INCREASE_ORDERBY``,
``_PREMATURE_ORDERBY``, ``_build_amount_increase_filter``, and
``_build_premature_filter`` in sync with
``skills/propose-amount-increase/references/`` and
``skills/propose-premature/references/``.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone

from app.providers.mcp.errors import McpToolError
from app.providers.odata.params import (
    ALPHANUMERIC_RE,
    DATE_RE,
    validate_odata_param,
)

logger = logging.getLogger(__name__)

_ACTIVE_STATUSES = ("0", "1", "2", "3", "4", "5", "6")
_INTEREST_CATEGORIES = ("02", "03", "04")

_AMOUNT_INCREASE_ORDERBY = "FinTransEstimatedInterestRate asc,TermEndDate desc"
# Premature deals are ordered by highest estimated interest rate first so that the
# most costly instruments (the ones users are most motivated to terminate early)
# appear first. TermEndDate desc is the tiebreaker to prefer longer-dated instruments.
_PREMATURE_ORDERBY = "FinTransEstimatedInterestRate desc,TermEndDate desc"

_ODATA_DATE_PATTERN = re.compile(r"/Date\((\d+)\)/")

_FIELD_MAP: dict[str, str] = {
    "CompanyCode": "companyCode",
    "CompanyCodeName": "companyCodeName",
    "FinancialTransaction": "financialTransactionNumber",
    "Counterparty": "counterparty",
    "BusinessPartnerName": "counterpartyName",
    "TermStartDate": "startTerm",
    "TermEndDate": "endTerm",
    "AmountInTransactionCurrency": "amountInTransactionCurrency",
    "FinTransFlowNomAmtCrcy": "nominalAmountCurrency",
    "ConditionPercentageRate": "percentageRate",
    "InterestMarkupMarkdownValue": "interestMarkupMarkdownValue",
    "InterestReference": "interestReference",
    "FinTransEstimatedInterestRate": "estimatedInterestRate",
    "FinConditionInterestCategory": "interestCategory",
    "FinCndnInterestCategoryName": "interestCategoryName",
}

_DATE_FIELDS = frozenset({"startTerm", "endTerm"})


def _format_odata_date(value: object) -> str:
    if value is None:
        return ""
    text = str(value)
    match = _ODATA_DATE_PATTERN.search(text)
    if match:
        epoch_ms = int(match.group(1))
        dt = datetime.fromtimestamp(epoch_ms / 1000, tz=timezone.utc)
        return dt.strftime("%Y-%m-%d")
    return text


def _build_amount_increase_filter(
    *,
    company_code: str,
    product_type: str,
    currency_code: str,
    payment_date: str,
    transaction_type: str = "",
    counterparty: str = "",
) -> str:
    safe_company = validate_odata_param(company_code, "company_code", ALPHANUMERIC_RE)
    safe_product = validate_odata_param(product_type, "product_type", ALPHANUMERIC_RE)
    safe_currency = validate_odata_param(
        currency_code, "currency_code", ALPHANUMERIC_RE
    )
    safe_date = validate_odata_param(payment_date, "payment_date", DATE_RE)

    clauses: list[str] = [
        f"CompanyCode eq '{safe_company}'",
        f"FinancialInstrumentProductType eq '{safe_product}'",
        f"TransactionCurrency eq '{safe_currency}'",
        f"TermEndDate gt datetime'{safe_date}T00:00:00'",
        "("
        + " or ".join(f"FinancialInstrumentStatus eq '{s}'" for s in _ACTIVE_STATUSES)
        + ")",
        "("
        + " or ".join(
            f"FinConditionInterestCategory eq '{c}'" for c in _INTEREST_CATEGORIES
        )
        + ")",
    ]

    if transaction_type:
        safe_txn = validate_odata_param(
            transaction_type, "transaction_type", ALPHANUMERIC_RE
        )
        clauses.append(f"FinancialInstrTransactionType eq '{safe_txn}'")
    else:
        clauses.append("FinInstrTransactionCategory eq '200'")

    if counterparty:
        safe_cp = validate_odata_param(counterparty, "counterparty", ALPHANUMERIC_RE)
        clauses.append(f"Counterparty eq '{safe_cp}'")

    return " and ".join(clauses)


def _build_premature_filter(
    *,
    company_code: str,
    product_type: str,
    currency_code: str,
    payment_date: str,
    transaction_type: str = "",
    counterparty: str = "",
) -> str:
    safe_company = validate_odata_param(company_code, "company_code", ALPHANUMERIC_RE)
    safe_product = validate_odata_param(product_type, "product_type", ALPHANUMERIC_RE)
    safe_date = validate_odata_param(payment_date, "payment_date", DATE_RE)

    clauses: list[str] = [
        f"CompanyCode eq '{safe_company}'",
        f"FinancialInstrumentProductType eq '{safe_product}'",
        f"TermStartDate le datetime'{safe_date}T00:00:00'",
        f"TermEndDate gt datetime'{safe_date}T00:00:00'",
        "AmountInTransactionCurrency ne 0",
        "("
        + " or ".join(f"FinancialInstrumentStatus eq '{s}'" for s in _ACTIVE_STATUSES)
        + ")",
        "("
        + " or ".join(
            f"FinConditionInterestCategory eq '{c}'" for c in _INTEREST_CATEGORIES
        )
        + ")",
    ]

    safe_currency = validate_odata_param(
        currency_code, "currency_code", ALPHANUMERIC_RE
    )
    clauses.append(f"TransactionCurrency eq '{safe_currency}'")

    if transaction_type:
        safe_txn = validate_odata_param(
            transaction_type, "transaction_type", ALPHANUMERIC_RE
        )
        clauses.append(f"FinancialInstrTransactionType eq '{safe_txn}'")
    else:
        clauses.append("FinInstrTransactionCategory eq '200'")

    if counterparty:
        safe_cp = validate_odata_param(counterparty, "counterparty", ALPHANUMERIC_RE)
        clauses.append(f"Counterparty eq '{safe_cp}'")

    return " and ".join(clauses)


def _transform_deals(results: list[dict[str, object]]) -> list[dict[str, str | int]]:
    transformed: list[dict[str, str | int]] = []
    for index, raw in enumerate(results):
        deal: dict[str, str | int] = {"item": index + 1}
        for sap_field, output_field in _FIELD_MAP.items():
            raw_value = raw.get(sap_field, "")
            if output_field in _DATE_FIELDS:
                deal[output_field] = _format_odata_date(raw_value)
            else:
                deal[output_field] = (
                    str(raw_value) if raw_value is not None and raw_value != "" else ""
                )
        transformed.append(deal)
    return transformed


class McpProposalBackend:
    """Stub backend kept for ProposalBackend Protocol compatibility.

    Active proposal fetching now happens via first-class MCP tools (built by
    ``app.providers.mcp.tool_factory``) called by the LLM directly. This
    backend's ``fetch_deals`` raises for any case so a stale call site is
    detected immediately rather than silently returning empty data.
    """

    def __init__(self) -> None:
        # Stage 6: McpProposalBackend has no MCP client of its own. The
        # active proposal fetching path is LLM-driven (first-class
        # mcp_TreaFinMCP_V2_list_Financial_Transaction tool, response
        # transformed by app.proposal.response_builder). The backend's
        # fetch_deals method exists only to surface stale call sites via
        # an explicit raise.
        return

    async def fetch_deals(
        self,
        *,
        case: str,
        company_code: str,
        product_type: str,
        currency_code: str,
        payment_date: str,
        key_date: str,
        transaction_type: str = "",
        counterparty: str = "",
    ) -> dict[str, list[dict[str, str | int]]]:
        del (
            company_code,
            product_type,
            currency_code,
            payment_date,
            key_date,
            transaction_type,
            counterparty,
        )
        raise McpToolError(
            tool_name="fetch_deals",
            detail=(
                f"McpProposalBackend.fetch_deals('{case}') is no longer wired "
                "as a runtime path. Proposal fetching now goes through "
                "first-class mcp_TreaFinMCP_V2_* tools under SKILL guidance."
            ),
        )
