from __future__ import annotations

import pytest


class TestChangerBackend:
    def test_stub_satisfies_protocol(self) -> None:
        from app.changer.backend import ChangerBackend, StubChangerBackend

        assert isinstance(StubChangerBackend(), ChangerBackend)

    def test_stub_is_distinct_instance(self) -> None:
        from app.changer.backend import StubChangerBackend

        a = StubChangerBackend()
        b = StubChangerBackend()
        assert a is not b

    def test_protocol_return_type_accepts_int_values(self) -> None:
        from app.changer.backend import ChangerBackend

        class IntBackend:
            async def change_amount_increase(self, **kwargs: str) -> dict[str, str]:
                return {"status": "201"}

            async def change_amount_decrease(self, **kwargs: str) -> dict[str, str]:
                return {"status": "201"}

            async def terminate_instrument(self, **kwargs: str) -> dict[str, str]:
                return {"status": "200"}

        backend = IntBackend()
        assert isinstance(backend, ChangerBackend)


class TestChangerBackendTerminateInstrument:
    def test_stub_satisfies_protocol(self) -> None:
        from app.changer.backend import ChangerBackend, StubChangerBackend

        assert isinstance(StubChangerBackend(), ChangerBackend)

    @pytest.mark.asyncio
    async def test_stub_terminate_instrument_returns_dict(self) -> None:
        from app.changer.backend import StubChangerBackend

        backend = StubChangerBackend()
        result = await backend.terminate_instrument(
            case="premature",
            company_code="1000",
            financial_transaction="FT-001",
            termination_date="2026-06-15",
        )
        assert isinstance(result, dict)

    @pytest.mark.asyncio
    async def test_stub_terminate_instrument_contains_status(self) -> None:
        from app.changer.backend import StubChangerBackend

        backend = StubChangerBackend()
        result = await backend.terminate_instrument(
            case="premature",
            company_code="1000",
            financial_transaction="FT-001",
            termination_date="2026-06-15",
        )
        assert "status" in result

    @pytest.mark.asyncio
    async def test_stub_terminate_instrument_contains_message(self) -> None:
        from app.changer.backend import StubChangerBackend

        backend = StubChangerBackend()
        result = await backend.terminate_instrument(
            case="premature",
            company_code="1000",
            financial_transaction="FT-001",
            termination_date="2026-06-15",
        )
        assert "message" in result


class TestChangerBackendChangeInstrument:
    def test_stub_satisfies_protocol_with_change_amount_increase(self) -> None:
        from app.changer.backend import ChangerBackend, StubChangerBackend

        assert isinstance(StubChangerBackend(), ChangerBackend)

    @pytest.mark.asyncio
    async def test_stub_change_amount_increase_returns_dict(self) -> None:
        from app.changer.backend import StubChangerBackend

        backend = StubChangerBackend()
        result = await backend.change_amount_increase(
            case="amount_increase",
            company_code="1000",
            financial_transaction="FT-001",
            flow_type="2100",
            increase_amount="500000.00",
            currency_code="EUR",
            payment_date="2026-06-15",
        )
        assert isinstance(result, dict)

    @pytest.mark.asyncio
    async def test_stub_change_amount_increase_contains_status(self) -> None:
        from app.changer.backend import StubChangerBackend

        backend = StubChangerBackend()
        result = await backend.change_amount_increase(
            case="amount_increase",
            company_code="1000",
            financial_transaction="FT-001",
            flow_type="2100",
            increase_amount="500000.00",
            currency_code="EUR",
            payment_date="2026-06-15",
        )
        assert "status" in result

    @pytest.mark.asyncio
    async def test_stub_change_amount_increase_contains_message(self) -> None:
        from app.changer.backend import StubChangerBackend

        backend = StubChangerBackend()
        result = await backend.change_amount_increase(
            case="amount_increase",
            company_code="1000",
            financial_transaction="FT-001",
            flow_type="2100",
            increase_amount="500000.00",
            currency_code="EUR",
            payment_date="2026-06-15",
        )
        assert "message" in result

    def test_protocol_requires_change_amount_increase(self) -> None:
        from app.changer.backend import ChangerBackend

        class IncompleteBackend:
            async def terminate_instrument(self, **kwargs: str) -> dict[str, str]:
                return {"status": "200"}

        assert not isinstance(IncompleteBackend(), ChangerBackend)
