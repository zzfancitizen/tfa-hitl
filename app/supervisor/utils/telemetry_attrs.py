from __future__ import annotations

import json
from typing import Final

# Tool names for LangChain @tool wrappers (kept across MCP refactor).
# These tools still exist on feat/mcp-first-class-tools and emit JSON outputs
# whose business fields we want surfaced as treasury.* span attributes.
_LANGCHAIN_TOOLS: Final[frozenset[str]] = frozenset(
    {
        "fetch_instrument_details",
        "change_amount_increase",
        "premature_payment",
    }
)

# MCP first-class tool name suffixes. The full LLM-facing tool name is
# ``mcp_<server>_<bare>`` (server prefix added by the MCP factory). Matching
# by suffix avoids hard-coding the server name (e.g. TreaFinMCP_V2) so the
# extractor stays correct if the deployment renames or pins a new version.
_MCP_LIST_FINANCIAL_TRANSACTION_SUFFIX: Final[str] = "list_Financial_Transaction"
_MCP_GET_INSTRUMENT_SUFFIX: Final[str] = "get_InterestRateInstrument_Details"
_MCP_LIST_MAINFLOW_SUFFIX: Final[str] = "list_MainFlow"


# ----- field maps (SAP / business → treasury.* span attribute) -------------

# OData v2 SAP field names (returned by mcp_TreaFinMCP_V2_list_Financial_Transaction).
# Source-of-truth: app/proposal/utils/mcp_backend.py::_FIELD_MAP keys.
_MCP_LIST_DEAL_FIELD_MAP: Final[dict[str, str]] = {
    "CompanyCode": "treasury.company_code",
    "FinancialTransaction": "treasury.financial_transaction",
    "FinancialInstrumentProductType": "treasury.product_type",
    "FinancialInstrTransactionType": "treasury.transaction_type",
}

# Business field names used by fetch_instrument_details LangChain tool output.
_INSTRUMENT_FIELD_MAP: Final[dict[str, str]] = {
    "company_code": "treasury.company_code",
    "transaction_number": "treasury.financial_transaction",
}

# OData v4 SAP field names (returned by V4 read tools).
_MCP_V4_INSTRUMENT_FIELD_MAP: Final[dict[str, str]] = {
    "CompanyCode": "treasury.company_code",
    "FinancialTransaction": "treasury.financial_transaction",
    "ProductType": "treasury.product_type",
    "TransactionType": "treasury.transaction_type",
}

_MCP_V4_MAINFLOW_FIELD_MAP: Final[dict[str, str]] = {
    "CompanyCode": "treasury.company_code",
    "FinancialTransaction": "treasury.financial_transaction",
}

# Business field names used by change tool outputs (changer write path).
_CHANGE_FIELD_MAP: Final[dict[str, str]] = {
    "company_code": "treasury.company_code",
    "product_type": "treasury.product_type",
    "transaction_type": "treasury.transaction_type",
}

# ``confirmation`` phase emits ``financial_transaction_number``; ``result``
# phase emits ``financial_transaction``. They never coexist in a single
# record, but precedence is fixed deterministically when they do.
_CHANGE_FT_KEYS: Final[tuple[str, ...]] = (
    "financial_transaction_number",
    "financial_transaction",
)


def _parse_json(output: str) -> object | None:
    try:
        return json.loads(output)
    except (json.JSONDecodeError, TypeError, ValueError):
        return None


def _is_error_envelope(data: object) -> bool:
    return isinstance(data, dict) and "error" in data


def _attrs_from_record(
    record: dict[str, object], field_map: dict[str, str]
) -> dict[str, str]:
    return {
        attr_name: str(record[src_key])
        for src_key, attr_name in field_map.items()
        if record.get(src_key)
    }


def _attrs_from_change_record(record: dict[str, object]) -> dict[str, str]:
    attrs = _attrs_from_record(record, _CHANGE_FIELD_MAP)
    for key in _CHANGE_FT_KEYS:
        value = record.get(key)
        if value:
            attrs["treasury.financial_transaction"] = str(value)
            break
    return attrs


def _odata_results(data: object) -> list[object] | None:
    if not isinstance(data, dict):
        return None
    d_block = data.get("d")
    if not isinstance(d_block, dict):
        return None
    results = d_block.get("results")
    if not isinstance(results, list):
        return None
    return results


def _attrs_from_mcp_list_financial_transaction(data: object) -> dict[str, str]:
    results = _odata_results(data)
    if results is None:
        return {}
    attrs: dict[str, str] = {"treasury.deal_count": str(len(results))}
    if results and isinstance(results[0], dict):
        attrs.update(_attrs_from_record(results[0], _MCP_LIST_DEAL_FIELD_MAP))
    return attrs


def _attrs_from_mcp_v4_instrument(data: object) -> dict[str, str]:
    if not isinstance(data, dict):
        return {}
    record: dict[str, object] | None = None
    if isinstance(data.get("d"), dict):
        record = data["d"]  # OData v2-style envelope
    elif isinstance(data.get("value"), list) and data["value"]:
        first = data["value"][0]
        if isinstance(first, dict):
            record = first  # OData v4-style envelope
    elif all(isinstance(k, str) for k in data.keys()):
        record = data  # plain record (no envelope)
    if record is None:
        return {}
    return _attrs_from_record(record, _MCP_V4_INSTRUMENT_FIELD_MAP)


def _attrs_from_mcp_v4_mainflow(data: object) -> dict[str, str]:
    if isinstance(data, dict):
        value = data.get("value")
        if isinstance(value, list):
            attrs: dict[str, str] = {"treasury.mainflow_count": str(len(value))}
            if value and isinstance(value[0], dict):
                attrs.update(_attrs_from_record(value[0], _MCP_V4_MAINFLOW_FIELD_MAP))
            return attrs
        results = _odata_results(data)
        if results is not None:
            attrs = {"treasury.mainflow_count": str(len(results))}
            if results and isinstance(results[0], dict):
                attrs.update(_attrs_from_record(results[0], _MCP_V4_MAINFLOW_FIELD_MAP))
            return attrs
    return {}


def _attrs_from_fetch_instrument_details(data: object) -> dict[str, str]:
    if isinstance(data, list):
        if not data or not isinstance(data[0], dict):
            return {}
        return _attrs_from_record(data[0], _INSTRUMENT_FIELD_MAP)
    if isinstance(data, dict):
        return _attrs_from_record(data, _INSTRUMENT_FIELD_MAP)
    return {}


def _attrs_from_change(data: object) -> dict[str, str]:
    if not isinstance(data, dict):
        return {}
    attrs: dict[str, str] = {}
    for nested_key in ("confirmation", "result"):
        nested = data.get(nested_key)
        if isinstance(nested, dict):
            attrs.update(_attrs_from_change_record(nested))
    premature_case = data.get("premature_case")
    if premature_case:
        attrs["treasury.premature_case"] = str(premature_case)
    return attrs


def extract_treasury_attrs(tool_name: str, output: str) -> dict[str, str]:
    """Map a tool's JSON output to ``treasury.*`` span attributes.

    Dispatches by tool name and returns an empty dict for unrecognised tools,
    parse errors, or error envelopes. Safe to call unconditionally on every
    ``on_tool_end`` event; non-treasury tools simply produce no attrs.
    """
    data = _parse_json(output)
    if data is None or _is_error_envelope(data):
        return {}

    # LangChain @tool wrappers: name matched verbatim.
    if tool_name in _LANGCHAIN_TOOLS:
        if tool_name == "fetch_instrument_details":
            return _attrs_from_fetch_instrument_details(data)
        # change_amount_increase / premature_payment share the same shape.
        return _attrs_from_change(data)

    # MCP first-class tools: name is mcp_<server>_<bare>; match by suffix.
    if tool_name.endswith(_MCP_LIST_FINANCIAL_TRANSACTION_SUFFIX):
        return _attrs_from_mcp_list_financial_transaction(data)
    if tool_name.endswith(_MCP_GET_INSTRUMENT_SUFFIX):
        return _attrs_from_mcp_v4_instrument(data)
    if tool_name.endswith(_MCP_LIST_MAINFLOW_SUFFIX):
        return _attrs_from_mcp_v4_mainflow(data)

    return {}
