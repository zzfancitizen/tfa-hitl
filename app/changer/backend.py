from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class ChangerBackend(Protocol):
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
    ) -> dict[str, str]: ...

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
    ) -> dict[str, str]: ...

    async def terminate_instrument(
        self,
        *,
        case: str,
        company_code: str,
        financial_transaction: str,
        termination_date: str,
    ) -> dict[str, str]: ...


class StubChangerBackend:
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
        return {
            "status": "201",
            "message": "Main flow created successfully",
            "company_code": company_code,
            "financial_transaction": financial_transaction,
        }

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
        return {
            "status": "201",
            "message": "Repayment cash flow created successfully",
            "company_code": company_code,
            "financial_transaction": financial_transaction,
        }

    async def terminate_instrument(
        self,
        *,
        case: str,
        company_code: str,
        financial_transaction: str,
        termination_date: str,
    ) -> dict[str, str]:
        return {
            "status": "200",
            "message": "Instrument terminated successfully",
            "company_code": company_code,
            "financial_transaction": financial_transaction,
        }
