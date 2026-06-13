from __future__ import annotations

import pytest

from app.common.backend import InstrumentReadBackend, StubInstrumentReadBackend


class TestInstrumentReadBackendProtocol:
    def test_protocol_is_runtime_checkable(self) -> None:
        assert isinstance(StubInstrumentReadBackend(), InstrumentReadBackend)

    def test_changer_stub_does_not_satisfy_protocol(self) -> None:
        """Stage 6: StubChangerBackend no longer implements
        ``fetch_instrument_details``; the read protocol is served only by
        ``StubInstrumentReadBackend`` to keep the read/write surfaces
        clearly separated."""
        from app.changer.backend import StubChangerBackend

        assert not isinstance(StubChangerBackend(), InstrumentReadBackend)


class TestStubInstrumentReadBackend:
    @pytest.mark.asyncio
    async def test_returns_list_of_dicts(self) -> None:
        stub = StubInstrumentReadBackend()
        result = await stub.fetch_instrument_details(
            company_code="1010", financial_transaction="500000001"
        )
        assert isinstance(result, list)
        assert len(result) >= 1
        assert isinstance(result[0], dict)

    @pytest.mark.asyncio
    async def test_result_contains_expected_keys(self) -> None:
        stub = StubInstrumentReadBackend()
        result = await stub.fetch_instrument_details(
            company_code="1010", financial_transaction="500000001"
        )
        row = result[0]
        assert "company_code" in row
        assert "transaction_number" in row
        assert row["company_code"] == "1010"
        assert row["transaction_number"] == "500000001"

    @pytest.mark.asyncio
    async def test_key_date_parameter_accepted(self) -> None:
        stub = StubInstrumentReadBackend()
        result = await stub.fetch_instrument_details(
            company_code="1010",
            financial_transaction="500000001",
            key_date="2025-06-15",
        )
        assert isinstance(result, list)
