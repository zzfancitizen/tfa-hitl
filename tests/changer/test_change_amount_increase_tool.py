from __future__ import annotations

import json
import logging

import pytest


class _StubBackend:
    def __init__(
        self, *, result: dict[str, str] | None = None, error: Exception | None = None
    ) -> None:
        self._result = result or {
            "status": "201",
            "message": "Main flow created successfully",
        }
        self._error = error
        self.calls: list[dict[str, str]] = []

    async def fetch_instrument_details(
        self, *, company_code: str, financial_transaction: str
    ) -> list[dict[str, str]]:
        return []

    async def change_amount_increase(self, **kwargs: str) -> dict[str, str]:
        self.calls.append(kwargs)
        if self._error:
            raise self._error
        return self._result


def _make_tool(
    backend: _StubBackend | None = None,
    agent_name: str = "changer",
    pending_action_store: object | None = None,
):
    from app.changer.hitl.store import InMemoryPendingActionStore
    from app.changer.tools.change_amount_increase_tool import (
        create_change_amount_increase_tool,
    )

    return create_change_amount_increase_tool(
        backend or _StubBackend(),
        agent_name=agent_name,
        pending_action_store=pending_action_store or InMemoryPendingActionStore(),
        context_id_provider=lambda: "ctx-1",
    )


_VALID_KWARGS: dict[str, str | bool] = {
    "case": "amount_increase",
    "company_code": "1000",
    "financial_transaction_number": "FT-001",
    "flow_type": "2100",
    "increase_amount": "500000.00",
    "currency_code": "EUR",
    "payment_date": "2026-06-15",
    "confirmed": False,
}


class TestChangeAmountIncreaseToolSchema:
    def test_tool_name(self) -> None:
        tool = _make_tool()
        assert tool.name == "change_amount_increase"

    def test_tool_has_description(self) -> None:
        tool = _make_tool()
        assert len(tool.description) > 0

    def test_handle_tool_error_enabled(self) -> None:
        tool = _make_tool()
        assert tool.handle_tool_error is True


class TestChangeAmountIncreasePhase1Confirm:
    @pytest.mark.asyncio
    async def test_returns_confirm_required_when_not_confirmed(self) -> None:
        backend = _StubBackend()
        tool = _make_tool(backend)
        result = await tool.ainvoke({**_VALID_KWARGS, "confirmed": False})
        parsed = json.loads(result)
        assert parsed["action"] == "confirm_required"

    @pytest.mark.asyncio
    async def test_confirm_includes_case(self) -> None:
        tool = _make_tool()
        result = await tool.ainvoke({**_VALID_KWARGS, "confirmed": False})
        parsed = json.loads(result)
        assert parsed["case"] == "amount_increase"

    @pytest.mark.asyncio
    async def test_confirm_includes_confirmation_details(self) -> None:
        tool = _make_tool()
        result = await tool.ainvoke({**_VALID_KWARGS, "confirmed": False})
        parsed = json.loads(result)
        confirmation = parsed["confirmation"]
        assert confirmation["company_code"] == "1000"
        assert confirmation["financial_transaction_number"] == "FT-001"
        assert confirmation["increase_amount"] == "500000.00"
        assert confirmation["currency_code"] == "EUR"
        assert confirmation["payment_date"] == "2026-06-15"
        assert confirmation["flow_type"] == "2100"

    @pytest.mark.asyncio
    async def test_confirm_does_not_call_backend(self) -> None:
        backend = _StubBackend()
        tool = _make_tool(backend)
        await tool.ainvoke({**_VALID_KWARGS, "confirmed": False})
        assert len(backend.calls) == 0


class TestChangeAmountIncreaseHardGate:
    @pytest.mark.asyncio
    async def test_confirmed_true_still_returns_confirm_required(self) -> None:
        backend = _StubBackend()
        tool = _make_tool(backend)
        result = await tool.ainvoke({**_VALID_KWARGS, "confirmed": True})
        parsed = json.loads(result)
        assert parsed["action"] == "confirm_required"

    @pytest.mark.asyncio
    async def test_confirmed_true_does_not_call_backend(self) -> None:
        backend = _StubBackend()
        tool = _make_tool(backend)
        await tool.ainvoke({**_VALID_KWARGS, "confirmed": True})
        assert len(backend.calls) == 0

    @pytest.mark.asyncio
    async def test_creates_pending_action_with_backend_argument_names(self) -> None:
        from app.changer.hitl.store import InMemoryPendingActionStore

        store = InMemoryPendingActionStore()
        tool = _make_tool(pending_action_store=store)
        await tool.ainvoke({**_VALID_KWARGS, "confirmed": True})
        pending = store.list_pending("ctx-1")
        assert len(pending) == 1
        assert pending[0].action_name == "change_amount_increase"
        assert pending[0].action_args == {
            "case": "amount_increase",
            "company_code": "1000",
            "financial_transaction": "FT-001",
            "flow_type": "2100",
            "increase_amount": "500000.00",
            "currency_code": "EUR",
            "payment_date": "2026-06-15",
        }

    @pytest.mark.asyncio
    async def test_output_includes_pending_action_id_and_transaction_number(
        self,
    ) -> None:
        tool = _make_tool()
        result = await tool.ainvoke({**_VALID_KWARGS, "confirmed": True})
        parsed = json.loads(result)
        assert parsed["pending_action_id"]
        assert parsed["financial_transaction_number"] == "FT-001"
        assert "FT-001" in parsed["approval_instruction"]

    @pytest.mark.asyncio
    async def test_backend_error_is_not_observable_during_prepare(self) -> None:
        backend = _StubBackend(error=RuntimeError("OData POST failed"))
        tool = _make_tool(backend)
        result = await tool.ainvoke({**_VALID_KWARGS, "confirmed": True})
        parsed = json.loads(result)
        assert parsed["action"] == "confirm_required"
        assert len(backend.calls) == 0


class TestChangeAmountIncreaseValidation:
    @pytest.mark.asyncio
    async def test_missing_company_code_returns_error(self) -> None:
        tool = _make_tool()
        result = await tool.ainvoke({**_VALID_KWARGS, "company_code": ""})
        assert "Error:" in result
        assert "company_code" in result

    @pytest.mark.asyncio
    async def test_missing_financial_transaction_returns_error(self) -> None:
        tool = _make_tool()
        result = await tool.ainvoke(
            {**_VALID_KWARGS, "financial_transaction_number": "  "}
        )
        assert "Error:" in result
        assert "financial_transaction_number" in result

    @pytest.mark.asyncio
    async def test_missing_multiple_params_lists_all(self) -> None:
        tool = _make_tool()
        result = await tool.ainvoke(
            {**_VALID_KWARGS, "company_code": "", "currency_code": ""}
        )
        assert "company_code" in result
        assert "currency_code" in result

    @pytest.mark.asyncio
    async def test_unsupported_case_returns_error(self) -> None:
        from app.guardrails.types import Enforcement, GuardrailConfig
        from app.guardrails.enforcer import Enforcer
        from app.changer.tools.change_amount_increase_tool import (
            create_change_amount_increase_tool,
        )

        enforcement = Enforcement.model_validate(
            {"supported_cases": ["amount_increase"]}
        )
        enforcer = Enforcer(GuardrailConfig(enforcement=enforcement))
        tool = create_change_amount_increase_tool(
            _StubBackend(), agent_name="changer", enforcer=enforcer
        )
        result = await tool.ainvoke({**_VALID_KWARGS, "case": "unknown_case"})
        assert "Error:" in result
        assert "unsupported_case" in result

    @pytest.mark.asyncio
    async def test_whitespace_only_params_treated_as_missing(self) -> None:
        tool = _make_tool()
        result = await tool.ainvoke({**_VALID_KWARGS, "flow_type": "   "})
        assert "Error:" in result
        assert "flow_type" in result


class TestChangeAmountIncreaseLogging:
    @pytest.mark.asyncio
    async def test_logs_tool_called(self, caplog: pytest.LogCaptureFixture) -> None:
        tool = _make_tool(agent_name="test-agent")
        with caplog.at_level(logging.INFO):
            await tool.ainvoke({**_VALID_KWARGS, "confirmed": False})
        tool_called = [r for r in caplog.records if r.message == "tool.called"]
        assert len(tool_called) >= 1
        assert tool_called[0].__dict__["agent_name"] == "test-agent"

    @pytest.mark.asyncio
    async def test_logs_tool_result(self, caplog: pytest.LogCaptureFixture) -> None:
        tool = _make_tool(agent_name="test-agent")
        with caplog.at_level(logging.INFO):
            await tool.ainvoke({**_VALID_KWARGS, "confirmed": False})
        tool_result = [r for r in caplog.records if r.message == "tool.result"]
        assert len(tool_result) >= 1
        assert tool_result[0].__dict__["agent_name"] == "test-agent"

    @pytest.mark.asyncio
    async def test_logs_success_false_on_error(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        tool = _make_tool(agent_name="test-agent")
        with caplog.at_level(logging.INFO):
            await tool.ainvoke({**_VALID_KWARGS, "company_code": ""})
        tool_result = [r for r in caplog.records if r.message == "tool.result"]
        assert len(tool_result) >= 1
        assert tool_result[0].__dict__["success"] is False


class TestChangeAmountIncreaseEnforcer:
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
        from app.changer.tools.change_amount_increase_tool import (
            create_change_amount_increase_tool,
        )

        return create_change_amount_increase_tool(
            backend or _StubBackend(),
            agent_name="changer",
            enforcer=enforcer,
            pending_action_store=InMemoryPendingActionStore(),
            context_id_provider=lambda: "ctx-1",
        )

    @pytest.mark.asyncio
    async def test_unsupported_case_from_enforcer(self) -> None:
        enforcer = self._make_enforcer(supported_cases=["amount_increase"])
        tool = self._make_tool_with_enforcer(enforcer)
        result = await tool.ainvoke({**_VALID_KWARGS, "case": "unknown_case"})
        assert "Error:" in result
        assert "unsupported_case" in result

    @pytest.mark.asyncio
    async def test_supported_case_from_enforcer_passes(self) -> None:
        enforcer = self._make_enforcer(supported_cases=["amount_increase"])
        tool = self._make_tool_with_enforcer(enforcer)
        result = await tool.ainvoke({**_VALID_KWARGS, "confirmed": False})
        parsed = json.loads(result)
        assert parsed["action"] == "confirm_required"

    @pytest.mark.asyncio
    async def test_company_code_not_allowed(self) -> None:
        enforcer = self._make_enforcer(allowed_company_codes=["2000"])
        tool = self._make_tool_with_enforcer(enforcer)
        result = await tool.ainvoke({**_VALID_KWARGS, "company_code": "1000"})
        assert "Error:" in result
        assert "company_code_not_allowed" in result

    @pytest.mark.asyncio
    async def test_no_enforcer_skips_case_check(self) -> None:
        tool = _make_tool()
        result = await tool.ainvoke(
            {**_VALID_KWARGS, "case": "premature", "confirmed": False}
        )
        parsed = json.loads(result)
        assert parsed["action"] == "confirm_required"
