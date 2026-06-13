from __future__ import annotations

import re
from datetime import datetime, timezone

_FIELD_MAP: dict[str, str] = {
    "CompanyCode": "company_code",
    "FinancialTransaction": "transaction_number",
    "Counterparty": "counterparty",
}


def _extract_main_flow_type(raw: dict[str, object]) -> str:
    main_flow = raw.get("_MainFlow")
    if not isinstance(main_flow, list) or len(main_flow) == 0:
        return ""
    first = main_flow[0]
    if not isinstance(first, dict):
        return ""
    value = first.get("FinTransFlowType", "")
    return str(value) if value is not None and value != "" else ""


def _extract_attribute(raw: dict[str, object]) -> tuple[str, str]:
    attr = raw.get("_Attribute")
    if not isinstance(attr, dict):
        return ("", "")
    start = attr.get("TermStartDate", "")
    end = attr.get("TermEndDate", "")
    return (
        str(start) if start is not None and start != "" else "",
        str(end) if end is not None and end != "" else "",
    )


def _extract_condition_rate(raw: dict[str, object]) -> str:
    condition = raw.get("_Condition")
    if not isinstance(condition, list) or len(condition) == 0:
        return ""
    first = condition[0]
    if not isinstance(first, dict):
        return ""
    value = first.get("ConditionPercentageRate", "")
    return str(value) if value is not None and value != "" else ""


def transform_instrument_details(
    results: list[dict[str, object]],
) -> list[dict[str, str]]:
    transformed: list[dict[str, str]] = []
    for raw in results:
        record: dict[str, str] = {}
        for sap_field, output_field in _FIELD_MAP.items():
            value = raw.get(sap_field, "")
            record[output_field] = (
                str(value) if value is not None and value != "" else ""
            )
        record["main_flow_type"] = _extract_main_flow_type(raw)
        term_start, term_end = _extract_attribute(raw)
        record["term_start"] = term_start
        record["term_end"] = term_end
        record["percentage_rate"] = _extract_condition_rate(raw)
        transformed.append(record)
    return transformed


_ODATA_DATE_PATTERN = re.compile(r"/Date\((\d+)\)/")

_V2_FIELD_MAP: dict[str, str] = {
    "CompanyCode": "company_code",
    "FinancialTransaction": "transaction_number",
    "Counterparty": "counterparty",
    "AmountInTransactionCurrency": "payment_amount",
    "ConditionPercentageRate": "percentage_rate",
    "TransactionCurrency": "payment_currency",
}

_V2_DATE_FIELDS: dict[str, str] = {
    "TermStartDate": "term_start",
    "TermEndDate": "term_end",
}


def _format_odata_v2_date(value: object) -> str:
    if value is None:
        return ""
    text = str(value)
    match = _ODATA_DATE_PATTERN.search(text)
    if match:
        epoch_ms = int(match.group(1))
        dt = datetime.fromtimestamp(epoch_ms / 1000, tz=timezone.utc)
        return dt.strftime("%Y-%m-%d")
    return text


def transform_transaction_manage_details(
    results: list[dict[str, object]],
) -> list[dict[str, str]]:
    transformed: list[dict[str, str]] = []
    for raw in results:
        record: dict[str, str] = {}
        for sap_field, output_field in _V2_FIELD_MAP.items():
            value = raw.get(sap_field, "")
            record[output_field] = (
                str(value) if value is not None and value != "" else ""
            )
        for sap_field, output_field in _V2_DATE_FIELDS.items():
            record[output_field] = _format_odata_v2_date(raw.get(sap_field))
        transformed.append(record)
    return transformed


def merge_instrument_details(
    v4_results: list[dict[str, str]],
    v2_results: list[dict[str, str]],
) -> list[dict[str, str]]:
    v2_lookup: dict[tuple[str, str], dict[str, str]] = {
        (r["company_code"], r["transaction_number"]): r for r in v2_results
    }
    merged: list[dict[str, str]] = []
    for v4_record in v4_results:
        key = (v4_record["company_code"], v4_record["transaction_number"])
        v2_record = v2_lookup.get(key, {})
        fill_from_v2 = {
            field: v2_value
            for field, v2_value in v2_record.items()
            if v2_value and (field not in v4_record or not v4_record[field])
        }
        merged.append({**v4_record, **fill_from_v2})
    return merged
