from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class ProposalBackend(Protocol):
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
    ) -> dict[str, list[dict[str, str | int]]]: ...


_AMOUNT_INCREASE_STUB = {
    "item": 1,
    "companyCode": "",
    "companyCodeName": "Sample Company",
    "financialTransactionNumber": "FT-00100001",
    "counterparty": "BP-100",
    "counterpartyName": "Sample Bank AG",
    "startTerm": "2026-01-01",
    "endTerm": "2026-12-31",
    "percentageRate": "3.50",
    "interestMarkupMarkdownValue": "",
    "interestReference": "",
    "estimatedInterestRate": "3.50",
    "interestCategory": "02",
    "interestCategoryName": "Fixed Rate",
    "amountInTransactionCurrency": "1000000.00",
    "nominalAmountCurrency": "",
}

_PREMATURE_STUB = {
    "item": 1,
    "companyCode": "",
    "companyCodeName": "Sample Company",
    "financialTransactionNumber": "FT-00100001",
    "counterparty": "BP-100",
    "counterpartyName": "Sample Bank AG",
    "startTerm": "2026-01-01",
    "endTerm": "2026-12-31",
    "percentageRate": "3.50",
    "interestMarkupMarkdownValue": "",
    "interestReference": "",
    "estimatedInterestRate": "3.50",
    "interestCategory": "02",
    "interestCategoryName": "Fixed Rate",
    "amountInTransactionCurrency": "1000000.00",
    "nominalAmountCurrency": "",
}


class StubProposalBackend:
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
        cp = counterparty or "BP-100"

        if case == "premature":
            deals = [
                {
                    **_PREMATURE_STUB,
                    "companyCode": company_code,
                    "counterparty": cp,
                    "nominalAmountCurrency": currency_code,
                }
            ]
            return {"prematureDeals": deals}

        deals = [
            {
                **_AMOUNT_INCREASE_STUB,
                "companyCode": company_code,
                "counterparty": cp,
                "nominalAmountCurrency": currency_code,
            }
        ]
        return {"amountIncreaseDeals": deals}
