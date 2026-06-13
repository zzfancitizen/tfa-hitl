from __future__ import annotations

from urllib.parse import quote

from app.providers.odata.params import (
    ALPHANUMERIC_RE as _ALPHANUMERIC_RE,
    AMOUNT_RE as _AMOUNT_RE,
    DATE_RE as _DATE_RE,
    validate_odata_param as _validate_odata_param,
)

INSTRUMENT_BASE_PATH = (
    "/sap/opu/odata4/sap/api_fintransintrstrateinstr"
    "/srvd_a2x/sap/fintransintrstrateinstr/0003/InterestRateInstrument"
)

INSTRUMENT_EXPAND = (
    "_MainFlow($top=1;$orderby=FinTransFlowPaymentDate asc;$select=FinTransFlowType),"
    "_Condition($top=1;$select=ConditionPercentageRate),"
    "_Attribute($select=TermStartDate,TermEndDate)"
)

INSTRUMENT_SELECT = "CompanyCode,FinancialTransaction,Counterparty"


def build_instrument_filter(*, company_code: str, financial_transaction: str) -> str:
    safe_company = _validate_odata_param(company_code, "company_code", _ALPHANUMERIC_RE)
    safe_txn = _validate_odata_param(
        financial_transaction, "financial_transaction", _ALPHANUMERIC_RE
    )
    return f"CompanyCode eq '{safe_company}' and FinancialTransaction eq '{safe_txn}'"


def build_change_main_flow_path(
    *, company_code: str, financial_transaction: str
) -> str:
    safe_company = _validate_odata_param(company_code, "company_code", _ALPHANUMERIC_RE)
    safe_txn = _validate_odata_param(
        financial_transaction, "financial_transaction", _ALPHANUMERIC_RE
    )
    return f"{INSTRUMENT_BASE_PATH}/{safe_company}/{safe_txn}/_MainFlow"


def build_change_main_flow_body(
    *,
    flow_type: str,
    payment_date: str,
    payt_amt: str,
    currency_code: str,
) -> dict[str, str | float]:
    _validate_odata_param(flow_type, "flow_type", _ALPHANUMERIC_RE)
    _validate_odata_param(payment_date, "payment_date", _DATE_RE)
    _validate_odata_param(currency_code, "currency_code", _ALPHANUMERIC_RE)
    if not _AMOUNT_RE.match(payt_amt):
        raise ValueError(f"Invalid payt_amt: {payt_amt!r}")
    return {
        "FinTransFlowType": flow_type,
        "FinTransFlowPaymentDate": payment_date,
        "FinTransFlowPaytAmt": float(payt_amt),
        "FinTransFlowPaytAmtCrcy": currency_code,
        "FinTransFlowCalculationDate": payment_date,
    }


def build_terminate_instrument_path(
    *, company_code: str, financial_transaction: str
) -> str:
    safe_company = _validate_odata_param(company_code, "company_code", _ALPHANUMERIC_RE)
    safe_txn = _validate_odata_param(
        financial_transaction, "financial_transaction", _ALPHANUMERIC_RE
    )
    return f"{INSTRUMENT_BASE_PATH}/{safe_company}/{safe_txn}/SAP__self.Terminate"


def build_terminate_instrument_body(
    *,
    payment_date: str,
) -> dict[str, str | float]:
    _validate_odata_param(payment_date, "payment_date", _DATE_RE)
    return {"FinTransactionTerminationDate": payment_date}


def build_fetch_instrument_details_path(
    *, company_code: str, financial_transaction: str
) -> str:
    odata_filter = build_instrument_filter(
        company_code=company_code,
        financial_transaction=financial_transaction,
    )
    expand_encoded = quote(INSTRUMENT_EXPAND)
    filter_encoded = quote(odata_filter)
    return (
        f"{INSTRUMENT_BASE_PATH}"
        f"?$expand={expand_encoded}"
        f"&$select={INSTRUMENT_SELECT}"
        f"&$filter={filter_encoded}"
    )


TRANSACTION_MANAGE_BASE_PATH = (
    "/sap/opu/odata/sap/C_FINTRANSACTIONMANAGE_CDS/C_FinTransactionManage"
)

TRANSACTION_MANAGE_SELECT = (
    "CompanyCode,FinancialTransaction,Counterparty,"
    "TermStartDate,TermEndDate,ConditionPercentageRate,"
    "AmountInTransactionCurrency,TransactionCurrency"
)


def build_fetch_transaction_manage_path(
    *, company_code: str, financial_transaction: str, key_date: str
) -> str:
    safe_company = _validate_odata_param(company_code, "company_code", _ALPHANUMERIC_RE)
    safe_txn = _validate_odata_param(
        financial_transaction, "financial_transaction", _ALPHANUMERIC_RE
    )
    _validate_odata_param(key_date, "key_date", _DATE_RE)
    odata_filter = (
        f"CompanyCode eq '{safe_company}' and FinancialTransaction eq '{safe_txn}'"
    )
    key_date_encoded = quote(f"datetime'{key_date}T00:00:00'")
    filter_encoded = quote(odata_filter)
    return (
        f"{TRANSACTION_MANAGE_BASE_PATH}"
        f"(P_KeyDate={key_date_encoded})"
        f"/Results"
        f"?$select={TRANSACTION_MANAGE_SELECT}"
        f"&$filter={filter_encoded}"
    )
