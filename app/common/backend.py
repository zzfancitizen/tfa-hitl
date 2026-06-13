from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class InstrumentReadBackend(Protocol):
    async def fetch_instrument_details(
        self,
        *,
        company_code: str,
        financial_transaction: str,
        key_date: str = "",
    ) -> list[dict[str, str]]: ...


class StubInstrumentReadBackend:
    async def fetch_instrument_details(
        self,
        *,
        company_code: str,
        financial_transaction: str,
        key_date: str = "",
    ) -> list[dict[str, str]]:
        return [
            {
                "company_code": company_code,
                "transaction_number": financial_transaction,
                "main_flow_type": "1000",
                "counterparty": "BP-001",
                "term_start": "2025-01-01",
                "term_end": "2026-01-01",
                "percentage_rate": "3.50",
                "payment_amount": "1000000.00",
                "payment_currency": "EUR",
            },
        ]
