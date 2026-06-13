from __future__ import annotations

from typing import Literal
from urllib.parse import quote

from pydantic import BaseModel, ConfigDict

from app.providers.odata.params import (
    ALPHANUMERIC_RE as _ALPHANUMERIC_RE,
    DATE_RE as _DATE_RE,
    validate_odata_param as _validate_odata_param,
)

ODataVersion = Literal["v2", "v4"]


class ODataRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    path: str
    version: ODataVersion


ODATA_BASE_PATH = "/sap/opu/odata/sap/C_FINTRANSACTIONMANAGE_CDS/C_FinTransactionManage"

SELECT_FIELDS = (
    "CompanyCode,"
    "CompanyCodeName,"
    "FinancialTransaction,"
    "Counterparty,"
    "BusinessPartnerName,"
    "TermStartDate,"
    "TermEndDate,"
    "AmountInTransactionCurrency,"
    "FinTransFlowNomAmtCrcy,"
    "ConditionPercentageRate,"
    "InterestMarkupMarkdownValue,"
    "InterestReference,"
    "FinTransEstimatedInterestRate,"
    "FinConditionInterestCategory,"
    "FinCndnInterestCategoryName"
)

_INTEREST_CATEGORIES = ("02", "03", "04")

_ACTIVE_STATUSES = ("0", "1", "2", "3", "4", "5", "6")

ORDERBY = "FinTransEstimatedInterestRate asc,TermEndDate desc"

# Premature deals are ordered by highest estimated interest rate first so that the
# most costly instruments (the ones users are most motivated to terminate early)
# appear first. TermEndDate desc is the tiebreaker to prefer longer-dated instruments.
PREMATURE_ORDERBY = "FinTransEstimatedInterestRate desc,TermEndDate desc"


def build_amount_increase_filter(
    *,
    company_code: str,
    product_type: str,
    currency_code: str,
    payment_date: str,
    transaction_type: str = "",
    counterparty: str = "",
) -> str:
    safe_company = _validate_odata_param(company_code, "company_code", _ALPHANUMERIC_RE)
    safe_product = _validate_odata_param(product_type, "product_type", _ALPHANUMERIC_RE)
    safe_currency = _validate_odata_param(
        currency_code, "currency_code", _ALPHANUMERIC_RE
    )
    safe_date = _validate_odata_param(payment_date, "payment_date", _DATE_RE)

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
        safe_txn_type = _validate_odata_param(
            transaction_type, "transaction_type", _ALPHANUMERIC_RE
        )
        clauses.append(f"FinancialInstrTransactionType eq '{safe_txn_type}'")
    else:
        clauses.append("FinInstrTransactionCategory eq '200'")

    if counterparty:
        safe_counterparty = _validate_odata_param(
            counterparty, "counterparty", _ALPHANUMERIC_RE
        )
        clauses.append(f"Counterparty eq '{safe_counterparty}'")

    return " and ".join(clauses)


def build_amount_increase_path(
    *,
    company_code: str,
    product_type: str,
    currency_code: str,
    payment_date: str,
    key_date: str,
    transaction_type: str = "",
    counterparty: str = "",
) -> ODataRequest:
    odata_filter = build_amount_increase_filter(
        company_code=company_code,
        product_type=product_type,
        currency_code=currency_code,
        payment_date=payment_date,
        transaction_type=transaction_type,
        counterparty=counterparty,
    )

    key_date_encoded = quote(f"datetime'{key_date}T00:00:00'")
    filter_encoded = quote(odata_filter)
    orderby_encoded = quote(ORDERBY)

    path = (
        f"{ODATA_BASE_PATH}"
        f"(P_KeyDate={key_date_encoded})"
        f"/Results"
        f"?$select={SELECT_FIELDS}"
        f"&$filter={filter_encoded}"
        f"&$orderby={orderby_encoded}"
        f"&$top=10"
    )
    return ODataRequest(path=path, version="v2")


def build_premature_filter(
    *,
    company_code: str,
    product_type: str,
    currency_code: str,
    payment_date: str,
    transaction_type: str = "",
    counterparty: str = "",
) -> str:
    safe_company = _validate_odata_param(company_code, "company_code", _ALPHANUMERIC_RE)
    safe_product = _validate_odata_param(product_type, "product_type", _ALPHANUMERIC_RE)
    safe_date = _validate_odata_param(payment_date, "payment_date", _DATE_RE)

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

    safe_currency = _validate_odata_param(
        currency_code, "currency_code", _ALPHANUMERIC_RE
    )
    clauses.append(f"TransactionCurrency eq '{safe_currency}'")

    if transaction_type:
        safe_txn_type = _validate_odata_param(
            transaction_type, "transaction_type", _ALPHANUMERIC_RE
        )
        clauses.append(f"FinancialInstrTransactionType eq '{safe_txn_type}'")
    else:
        clauses.append("FinInstrTransactionCategory eq '200'")

    if counterparty:
        safe_counterparty = _validate_odata_param(
            counterparty, "counterparty", _ALPHANUMERIC_RE
        )
        clauses.append(f"Counterparty eq '{safe_counterparty}'")

    return " and ".join(clauses)


def build_premature_path(
    *,
    company_code: str,
    product_type: str,
    currency_code: str,
    payment_date: str,
    key_date: str,
    transaction_type: str = "",
    counterparty: str = "",
) -> ODataRequest:
    odata_filter = build_premature_filter(
        company_code=company_code,
        product_type=product_type,
        currency_code=currency_code,
        payment_date=payment_date,
        transaction_type=transaction_type,
        counterparty=counterparty,
    )

    key_date_encoded = quote(f"datetime'{key_date}T00:00:00'")
    filter_encoded = quote(odata_filter)
    orderby_encoded = quote(PREMATURE_ORDERBY)

    path = (
        f"{ODATA_BASE_PATH}"
        f"(P_KeyDate={key_date_encoded})"
        f"/Results"
        f"?$select={SELECT_FIELDS}"
        f"&$filter={filter_encoded}"
        f"&$orderby={orderby_encoded}"
        f"&$top=10"
    )
    return ODataRequest(path=path, version="v2")
