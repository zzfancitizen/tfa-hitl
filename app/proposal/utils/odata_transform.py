from __future__ import annotations

import re
from datetime import datetime, timezone

from app.proposal.utils.odata import ODataVersion

_ODATA_DATE_PATTERN = re.compile(r"/Date\((\d+)\)/")

_COMMON_FIELD_MAP: dict[str, str] = {
    "CompanyCode": "companyCode",
    "CompanyCodeName": "companyCodeName",
    "FinancialTransaction": "financialTransactionNumber",
    "Counterparty": "counterparty",
    "BusinessPartnerName": "counterpartyName",
    "TermStartDate": "startTerm",
    "TermEndDate": "endTerm",
    "AmountInTransactionCurrency": "amountInTransactionCurrency",
    "FinTransFlowNomAmtCrcy": "nominalAmountCurrency",
}

RATE_FIELD_MAP: dict[str, str] = {
    "ConditionPercentageRate": "percentageRate",
    "InterestMarkupMarkdownValue": "interestMarkupMarkdownValue",
    "InterestReference": "interestReference",
    "FinTransEstimatedInterestRate": "estimatedInterestRate",
    "FinConditionInterestCategory": "interestCategory",
    "FinCndnInterestCategoryName": "interestCategoryName",
}

_DATE_OUTPUT_FIELDS = frozenset({"startTerm", "endTerm"})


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


def _format_v4_date(value: object) -> str:
    if value is None:
        return ""
    return str(value)


def transform_odata_deals(
    results: list[dict[str, object]],
    *,
    version: ODataVersion = "v2",
    rate_field_map: dict[str, str] = RATE_FIELD_MAP,
) -> list[dict[str, str | int]]:
    format_date = _format_v4_date if version == "v4" else _format_odata_date
    combined_map = {**_COMMON_FIELD_MAP, **rate_field_map}
    transformed: list[dict[str, str | int]] = []
    for index, raw in enumerate(results):
        deal: dict[str, str | int] = {"item": index + 1}
        for sap_field, output_field in combined_map.items():
            raw_value = raw.get(sap_field, "")
            if output_field in _DATE_OUTPUT_FIELDS:
                deal[output_field] = format_date(raw_value)
            else:
                deal[output_field] = (
                    str(raw_value) if raw_value is not None and raw_value != "" else ""
                )
        transformed.append(deal)
    return transformed
