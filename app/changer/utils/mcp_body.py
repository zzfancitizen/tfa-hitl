"""V4 MCP write-path body builders.

This module is the dedicated home for body builders that prepare arguments
for the V4 MCP write tools (``create_MainFlow`` and ``action_Terminate``).
Both write tools are wrapper-orchestrated: the changer backend reaches
them through ``McpClient.call_tool(...)`` transport directly. They are
NOT exposed to the LLM as first-class ``mcp_<server>_<tool>`` LangChain
tools — transport and LLM exposure layers are decoupled.

It is intentionally separate from ``app/changer/utils/odata.py`` — that
module belongs to the OData REST changer backend; this one belongs to
the MCP-V4 write path. Different transports, different concerns.
"""

from __future__ import annotations

from app.providers.odata.params import (
    ALPHANUMERIC_RE as _ALPHANUMERIC_RE,
    AMOUNT_RE as _AMOUNT_RE,
    DATE_RE as _DATE_RE,
    validate_odata_param as _validate_odata_param,
)


def build_create_main_flow_v4_body(
    *,
    template_main_flow: dict[str, object],
    flow_type: str,
    payt_amt: str,
    payt_amt_crcy: str,
    payment_date: str,
) -> dict[str, object]:
    """Build the V4 ``create_MainFlow`` request body.

    The V4 OData service rejects creates that omit any of the 19 fields
    its schema lists, but only a small subset is actually user-supplied:
    ``flow_type``, ``payt_amt``, ``payt_amt_crcy``, ``payment_date``.
    The rest are filled by 8 hard-coded business rules verified end-to-end
    in Stage 3 smoke (``scripts/probe_mcp_v4_write_output.json`` step 5):

    1. NomAmt              = PaytAmt
    2. NomAmtCrcy          = PaytAmtCrcy
    3. PaymentDate         = CalcDate (caller passes the same value to both)
    4. PaytRateInPercent   = 100
    5. PositionAmount      = PaytAmt
    6. PosAmtCrcy          = PaytAmtCrcy
    7. LoclCrcyCnvrsnRate  = 1   (same-currency invariant)
    8. InLoclCrcyPaytAmt   = PaytAmt   (same-currency invariant)

    Cross-currency main flows do not exist in the business; the helper
    enforces this by asserting that the existing main flow's
    ``LocalCurrency`` matches ``payt_amt_crcy`` and raising ``ValueError``
    on mismatch.

    Returns a flat dict of lowercase keys ready for direct use as the
    arguments dict passed to ``McpClient.call_tool("create_MainFlow", body)``.
    Numeric fields are floats, bool fields are bools, lists are lists —
    no string coercion (Stage 3 fix in ``McpClient`` relies on this).
    """
    _validate_odata_param(flow_type, "flow_type", _ALPHANUMERIC_RE)
    _validate_odata_param(payt_amt_crcy, "payt_amt_crcy", _ALPHANUMERIC_RE)
    if not _DATE_RE.match(payment_date):
        raise ValueError(f"Invalid payment_date: {payment_date!r}")
    if not _AMOUNT_RE.match(payt_amt):
        raise ValueError(f"Invalid payt_amt: {payt_amt!r}")

    local_currency_raw = template_main_flow.get("LocalCurrency")
    if not isinstance(local_currency_raw, str) or not local_currency_raw:
        raise ValueError(
            "template main_flow is missing LocalCurrency — cannot apply "
            "same-currency invariant"
        )
    if local_currency_raw != payt_amt_crcy:
        raise ValueError(
            f"Cross-currency main flow not supported: template LocalCurrency="
            f"{local_currency_raw!r}, payt_amt_crcy={payt_amt_crcy!r}"
        )

    payt_amt_float = float(payt_amt)

    return {
        # User-supplied
        "fintransflowtype": flow_type,
        "fintransflowpaymentdate": payment_date,
        "fintransflowpaytamt": payt_amt_float,
        "fintransflowpaytamtcrcy": payt_amt_crcy,
        "fintransflowcalculationdate": payment_date,
        # Business-mirror rules (1, 2, 5, 6, 8)
        "fintransflownomamt": payt_amt_float,
        "fintransflownomamtcrcy": payt_amt_crcy,
        "fintransflowpositionamount": payt_amt_float,
        "fintransflwposamtcrcy": payt_amt_crcy,
        "fintransflowinloclcrcypaytamt": payt_amt_float,
        # Template-derived (same-currency invariant guarantees match)
        "localcurrency": local_currency_raw,
        # Hardcoded constants (rules 4, 7 + zero/empty defaults)
        "fintransflowloclcrcycnvrsnrate": 1,
        "fintranspaytrateinpercent": 100,
        "paymentwithaccruedintrstamount": 0,
        "assignmentreference": "",
        "fintransflwloclcrcyamtcalctype": "",
        "flowcalcdateisexclusive": False,
        "flowcalcdateismonthend": False,
        "sap_messages": [],
    }
