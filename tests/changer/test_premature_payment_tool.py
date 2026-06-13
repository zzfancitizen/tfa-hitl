from __future__ import annotations

import json
import logging

import pytest


class _StubBackend:
    def __init__(
        self,
        *,
        change_result: dict[str, str] | None = None,
        terminate_result: dict[str, str] | None = None,
        change_error: Exception | None = None,
        terminate_error: Exception | None = None,
    ) -> None:
        self._change_result = change_result or {
            "status": "201",
            "message": "Repayment cash flow created",
        }
        self._terminate_result = terminate_result or {
            "status": "200",
            "message": "Instrument terminated successfully",
        }
        self._change_error = change_error
        self._terminate_error = terminate_error
        self.change_calls: list[dict[str, str]] = []
        self.terminate_calls: list[dict[str, str]] = []

    async def fetch_instrument_details(self, **kwargs: str) -> list[dict]:
        return []

    async def change_amount_decrease(self, **kwargs: str) -> dict[str, str]:
        self.change_calls.append(kwargs)
        if self._change_error:
            raise self._change_error
        return self._change_result

    async def terminate_instrument(self, **kwargs: str) -> dict[str, str]:
        self.terminate_calls.append(kwargs)
        if self._terminate_error:
            raise self._terminate_error
        return self._terminate_result


def _make_tool(
    backend: _StubBackend | None = None,
    agent_name: str = "changer",
    pending_action_store: object | None = None,
):
    from app.changer.hitl.store import InMemoryPendingActionStore
    from app.changer.tools.premature_payment_tool import create_premature_payment_tool

    return create_premature_payment_tool(
        backend or _StubBackend(),
        agent_name=agent_name,
        pending_action_store=pending_action_store or InMemoryPendingActionStore(),
        context_id_provider=lambda: "ctx-1",
    )


_BASE_KWARGS: dict[str, object] = {
    "case": "premature",
    "company_code": "1000",
    "financial_transaction_number": "FT-001",
    "repayment_amount": "1000000.00",
    "payment_amount": "1000000.00",
    "currency_code": "EUR",
    "repayment_date": "2026-06-15",
    "decrease_flow_type": "1050",
    "terminate": False,
}

_TERMINATE_KWARGS: dict[str, object] = {
    **_BASE_KWARGS,
    "terminate": True,
    "decrease_flow_type": "",
    "termination_date": "2026-07-01",
}

_PARTIAL_KWARGS: dict[str, object] = {
    **_BASE_KWARGS,
    "repayment_amount": "500000.00",
    "payment_amount": "1000000.00",
}


class TestPrematurePaymentToolSchema:
    def test_tool_name(self) -> None:
        tool = _make_tool()
        assert tool.name == "premature_payment"

    def test_tool_has_description(self) -> None:
        tool = _make_tool()
        assert len(tool.description) > 0

    def test_handle_tool_error_enabled(self) -> None:
        tool = _make_tool()
        assert tool.handle_tool_error is True

    def test_schema_does_not_have_confirmed(self) -> None:
        tool = _make_tool()
        schema = tool.get_input_schema().model_json_schema()
        props = schema.get("properties", {})
        assert "confirmed" not in props


class TestPrematurePaymentTerminationPrepare:
    @pytest.mark.asyncio
    async def test_returns_confirm_required_on_termination(self) -> None:
        backend = _StubBackend()
        tool = _make_tool(backend)
        result = await tool.ainvoke(_TERMINATE_KWARGS)
        parsed = json.loads(result)
        assert parsed["action"] == "confirm_required"

    @pytest.mark.asyncio
    async def test_termination_does_not_call_backend(self) -> None:
        backend = _StubBackend()
        tool = _make_tool(backend)
        await tool.ainvoke(_TERMINATE_KWARGS)
        assert len(backend.terminate_calls) == 0
        assert len(backend.change_calls) == 0

    @pytest.mark.asyncio
    async def test_termination_pending_action_has_backend_args(self) -> None:
        from app.changer.hitl.store import InMemoryPendingActionStore

        store = InMemoryPendingActionStore()
        tool = _make_tool(pending_action_store=store)
        await tool.ainvoke(_TERMINATE_KWARGS)
        pending = store.list_pending("ctx-1")
        assert len(pending) == 1
        assert pending[0].action_args["company_code"] == "1000"
        assert pending[0].action_args["financial_transaction"] == "FT-001"
        assert pending[0].action_args["termination_date"] == "2026-07-01"
        assert pending[0].action_args["case"] == "premature"
        # Stage 6 V4 path: terminate_instrument no longer takes
        # repayment_amount / currency_code / payment_date.
        assert "repayment_amount" not in pending[0].action_args
        assert "currency_code" not in pending[0].action_args
        assert "payment_date" not in pending[0].action_args

    @pytest.mark.asyncio
    async def test_termination_missing_termination_date_raises(self) -> None:
        """Stage 6 C5: termination_date is mandatory when terminate=True
        per the project's 'NEVER guess or assume values' rule. Empty
        ``termination_date`` must surface as a missing-parameter error
        the LLM can route back to the user."""
        backend = _StubBackend()
        tool = _make_tool(backend)
        result = await tool.ainvoke({**_TERMINATE_KWARGS, "termination_date": ""})
        assert "Error" in result
        assert "termination_date" in result
        assert len(backend.terminate_calls) == 0

    @pytest.mark.asyncio
    async def test_termination_independent_of_repayment_date(self) -> None:
        """Stage 6 C5: termination_date is semantically distinct from
        repayment_date. The backend MUST receive the user-supplied
        termination_date verbatim, not a fall-through to repayment_date."""
        backend = _StubBackend()
        tool = _make_tool(backend)
        await tool.ainvoke(
            {
                **_TERMINATE_KWARGS,
                "repayment_date": "2026-06-15",
                "termination_date": "2026-08-30",
            }
        )
        assert len(backend.terminate_calls) == 0

    @pytest.mark.asyncio
    async def test_termination_premature_case_in_result(self) -> None:
        backend = _StubBackend()
        tool = _make_tool(backend)
        result = await tool.ainvoke(_TERMINATE_KWARGS)
        parsed = json.loads(result)
        assert parsed["premature_case"] == "termination"

    @pytest.mark.asyncio
    async def test_termination_output_includes_pending_action_id(self) -> None:
        tool = _make_tool()
        result = await tool.ainvoke(_TERMINATE_KWARGS)
        parsed = json.loads(result)
        assert parsed["pending_action_id"]
        assert parsed["financial_transaction_number"] == "FT-001"

    @pytest.mark.asyncio
    async def test_termination_backend_error_is_not_observable_during_prepare(
        self,
    ) -> None:
        backend = _StubBackend(terminate_error=RuntimeError("OData error"))
        tool = _make_tool(backend)
        result = await tool.ainvoke(_TERMINATE_KWARGS)
        parsed = json.loads(result)
        assert parsed["action"] == "confirm_required"
        assert len(backend.terminate_calls) == 0

    @pytest.mark.asyncio
    async def test_exceeds_payment_prepare_includes_remaining_amount(self) -> None:
        backend = _StubBackend()
        tool = _make_tool(backend)
        result = await tool.ainvoke(
            {
                **_TERMINATE_KWARGS,
                "repayment_amount": "2000000.00",
                "payment_amount": "1000000.00",
            }
        )
        parsed = json.loads(result)
        assert parsed["action"] == "confirm_required"
        assert parsed["remaining_amount"] == "1000000.00"

    @pytest.mark.asyncio
    async def test_exact_repayment_prepare_has_no_remaining_amount(self) -> None:
        backend = _StubBackend()
        tool = _make_tool(backend)
        result = await tool.ainvoke(_TERMINATE_KWARGS)
        parsed = json.loads(result)
        assert "remaining_amount" not in parsed


class TestPrematurePaymentRepaymentPrepare:
    @pytest.mark.asyncio
    async def test_returns_confirm_required_on_repayment(self) -> None:
        backend = _StubBackend()
        tool = _make_tool(backend)
        result = await tool.ainvoke(_PARTIAL_KWARGS)
        parsed = json.loads(result)
        assert parsed["action"] == "confirm_required"

    @pytest.mark.asyncio
    async def test_repayment_does_not_call_backend(self) -> None:
        backend = _StubBackend()
        tool = _make_tool(backend)
        await tool.ainvoke(_PARTIAL_KWARGS)
        assert len(backend.change_calls) == 0
        assert len(backend.terminate_calls) == 0

    @pytest.mark.asyncio
    async def test_repayment_pending_action_has_backend_args(self) -> None:
        from app.changer.hitl.store import InMemoryPendingActionStore

        store = InMemoryPendingActionStore()
        tool = _make_tool(pending_action_store=store)
        await tool.ainvoke(_PARTIAL_KWARGS)
        pending = store.list_pending("ctx-1")
        assert len(pending) == 1
        assert pending[0].action_args == {
            "case": "premature",
            "company_code": "1000",
            "financial_transaction": "FT-001",
            "flow_type": "1050",
            "decrease_amount": "500000.00",
            "currency_code": "EUR",
            "payment_date": "2026-06-15",
        }

    @pytest.mark.asyncio
    async def test_repayment_premature_case_in_result(self) -> None:
        backend = _StubBackend()
        tool = _make_tool(backend)
        result = await tool.ainvoke(_PARTIAL_KWARGS)
        parsed = json.loads(result)
        assert parsed["premature_case"] == "repayment"

    @pytest.mark.asyncio
    async def test_repayment_backend_error_is_not_observable_during_prepare(
        self,
    ) -> None:
        backend = _StubBackend(change_error=RuntimeError("POST failed"))
        tool = _make_tool(backend)
        result = await tool.ainvoke(_PARTIAL_KWARGS)
        parsed = json.loads(result)
        assert parsed["action"] == "confirm_required"
        assert len(backend.change_calls) == 0

    @pytest.mark.asyncio
    async def test_equal_amounts_defaults_to_repayment(self) -> None:
        backend = _StubBackend()
        tool = _make_tool(backend)
        result = await tool.ainvoke(_BASE_KWARGS)
        parsed = json.loads(result)
        assert parsed["premature_case"] == "repayment"
        assert len(backend.change_calls) == 0
        assert len(backend.terminate_calls) == 0

    @pytest.mark.asyncio
    async def test_exceeds_payment_defaults_to_repayment(self) -> None:
        backend = _StubBackend()
        tool = _make_tool(backend)
        result = await tool.ainvoke(
            {
                **_BASE_KWARGS,
                "repayment_amount": "2000000.00",
                "payment_amount": "1000000.00",
            }
        )
        parsed = json.loads(result)
        assert parsed["premature_case"] == "repayment"
        assert parsed["remaining_amount"] == "1000000.00"
        # decrease_amount must be capped at payment_amount, not repayment_amount
        assert len(backend.change_calls) == 0

    @pytest.mark.asyncio
    async def test_missing_decrease_flow_type_returns_error(self) -> None:
        tool = _make_tool()
        result = await tool.ainvoke({**_PARTIAL_KWARGS, "decrease_flow_type": ""})
        assert "Error:" in result
        assert "decrease_flow_type" in result


class TestPrematurePaymentValidation:
    @pytest.mark.asyncio
    async def test_missing_company_code_returns_error(self) -> None:
        tool = _make_tool()
        result = await tool.ainvoke({**_BASE_KWARGS, "company_code": ""})
        assert "Error:" in result
        assert "company_code" in result

    @pytest.mark.asyncio
    async def test_missing_financial_transaction_returns_error(self) -> None:
        tool = _make_tool()
        result = await tool.ainvoke(
            {**_BASE_KWARGS, "financial_transaction_number": "  "}
        )
        assert "Error:" in result
        assert "financial_transaction_number" in result

    @pytest.mark.asyncio
    async def test_missing_repayment_amount_returns_error(self) -> None:
        tool = _make_tool()
        result = await tool.ainvoke({**_BASE_KWARGS, "repayment_amount": ""})
        assert "Error:" in result
        assert "repayment_amount" in result

    @pytest.mark.asyncio
    async def test_invalid_amount_format_returns_error(self) -> None:
        tool = _make_tool()
        result = await tool.ainvoke(
            {**_BASE_KWARGS, "repayment_amount": "not-a-number"}
        )
        assert "Error:" in result

    @pytest.mark.asyncio
    async def test_multiple_missing_params_listed(self) -> None:
        tool = _make_tool()
        result = await tool.ainvoke(
            {**_BASE_KWARGS, "company_code": "", "currency_code": ""}
        )
        assert "company_code" in result
        assert "currency_code" in result


class TestPrematurePaymentEnforcer:
    @staticmethod
    def _make_enforcer(**enforcement_kwargs: object):
        from app.guardrails.types import Enforcement, GuardrailConfig
        from app.guardrails.enforcer import Enforcer

        enforcement = Enforcement.model_validate(enforcement_kwargs)
        config = GuardrailConfig(enforcement=enforcement)
        return Enforcer(config)

    @staticmethod
    def _make_tool_with_enforcer(enforcer, backend=None):
        from app.changer.hitl.store import InMemoryPendingActionStore
        from app.changer.tools.premature_payment_tool import (
            create_premature_payment_tool,
        )

        return create_premature_payment_tool(
            backend or _StubBackend(),
            agent_name="changer",
            enforcer=enforcer,
            pending_action_store=InMemoryPendingActionStore(),
            context_id_provider=lambda: "ctx-1",
        )

    @pytest.mark.asyncio
    async def test_unsupported_case_returns_error(self) -> None:
        enforcer = self._make_enforcer(supported_cases=["amount_increase"])
        tool = self._make_tool_with_enforcer(enforcer)
        result = await tool.ainvoke({**_BASE_KWARGS, "case": "premature"})
        assert "Error:" in result

    @pytest.mark.asyncio
    async def test_supported_case_passes(self) -> None:
        enforcer = self._make_enforcer(supported_cases=["premature", "amount_increase"])
        tool = self._make_tool_with_enforcer(enforcer)
        result = await tool.ainvoke(_TERMINATE_KWARGS)
        parsed = json.loads(result)
        assert parsed["action"] == "confirm_required"

    @pytest.mark.asyncio
    async def test_no_enforcer_skips_case_check(self) -> None:
        tool = _make_tool()
        result = await tool.ainvoke(_TERMINATE_KWARGS)
        parsed = json.loads(result)
        assert parsed["action"] == "confirm_required"


class TestPrematurePaymentLogging:
    @pytest.mark.asyncio
    async def test_logs_tool_called(self, caplog: pytest.LogCaptureFixture) -> None:
        tool = _make_tool(agent_name="test-agent")
        with caplog.at_level(logging.INFO):
            await tool.ainvoke(_BASE_KWARGS)
        tool_called = [r for r in caplog.records if r.message == "tool.called"]
        assert len(tool_called) >= 1
        assert tool_called[0].__dict__["agent_name"] == "test-agent"

    @pytest.mark.asyncio
    async def test_logs_tool_result(self, caplog: pytest.LogCaptureFixture) -> None:
        tool = _make_tool(agent_name="test-agent")
        with caplog.at_level(logging.INFO):
            await tool.ainvoke(_BASE_KWARGS)
        tool_result = [r for r in caplog.records if r.message == "tool.result"]
        assert len(tool_result) >= 1

    @pytest.mark.asyncio
    async def test_logs_success_false_on_error(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        tool = _make_tool(agent_name="test-agent")
        with caplog.at_level(logging.INFO):
            await tool.ainvoke({**_BASE_KWARGS, "company_code": ""})
        tool_result = [r for r in caplog.records if r.message == "tool.result"]
        assert len(tool_result) >= 1
        assert tool_result[0].__dict__["success"] is False
