from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.changer.hitl.store import InMemoryPendingActionStore
from app.changer.hitl.types import HumanActionRequest


class _Backend:
    def __init__(self, *, error: Exception | None = None) -> None:
        self.error = error
        self.increase_calls: list[dict[str, str]] = []
        self.decrease_calls: list[dict[str, str]] = []
        self.terminate_calls: list[dict[str, str]] = []

    async def change_amount_increase(self, **kwargs: str) -> dict[str, str]:
        self.increase_calls.append(kwargs)
        if self.error:
            raise self.error
        return {"status": "201"}

    async def change_amount_decrease(self, **kwargs: str) -> dict[str, str]:
        self.decrease_calls.append(kwargs)
        if self.error:
            raise self.error
        return {"status": "201"}

    async def terminate_instrument(self, **kwargs: str) -> dict[str, str]:
        self.terminate_calls.append(kwargs)
        if self.error:
            raise self.error
        return {"status": "200"}


def _request(
    *,
    action_name: str = "change_amount_increase",
    case: str = "amount_increase",
    action_args: dict[str, str | bool] | None = None,
    status: str = "approved",
) -> HumanActionRequest:
    now = datetime.now(UTC)
    return HumanActionRequest.model_validate(
        {
            "pending_action_id": "pending-1",
            "context_id": "ctx-1",
            "agent_name": "changer",
            "action_name": action_name,
            "case": case,
            "financial_transaction_number": "FT-001",
            "display_summary": "summary",
            "action_args": action_args
            or {
                "case": "amount_increase",
                "company_code": "1000",
                "financial_transaction": "FT-001",
                "flow_type": "2100",
                "increase_amount": "500000.00",
                "currency_code": "EUR",
                "payment_date": "2026-06-15",
            },
            "status": status,
            "created_at": now.isoformat(),
            "updated_at": now.isoformat(),
            "expires_at": (now + timedelta(minutes=30)).isoformat(),
        }
    )


@pytest.mark.asyncio
async def test_executes_amount_increase_with_stored_args() -> None:
    from app.changer.hitl.executor import ApprovedActionExecutor

    backend = _Backend()
    store = InMemoryPendingActionStore()
    request = store.create(_request(status="pending"))
    approved = store.mark_status(request.pending_action_id, "approved")

    result = await ApprovedActionExecutor(backend, store).execute(approved)

    assert result["action"] == "executed"
    assert backend.increase_calls == [approved.action_args]
    assert store.get(approved.pending_action_id).status == "executed"


@pytest.mark.asyncio
async def test_executes_premature_repayment_with_stored_args() -> None:
    from app.changer.hitl.executor import ApprovedActionExecutor

    backend = _Backend()
    store = InMemoryPendingActionStore()
    request = store.create(
        _request(
            action_name="premature_payment",
            case="premature",
            action_args={
                "case": "premature",
                "company_code": "1000",
                "financial_transaction": "FT-001",
                "flow_type": "1050",
                "decrease_amount": "500000.00",
                "currency_code": "EUR",
                "payment_date": "2026-06-15",
            },
            status="pending",
        )
    )
    approved = store.mark_status(request.pending_action_id, "approved")

    await ApprovedActionExecutor(backend, store).execute(approved)

    assert backend.decrease_calls == [approved.action_args]
    assert backend.terminate_calls == []


@pytest.mark.asyncio
async def test_executes_premature_termination_with_stored_args() -> None:
    from app.changer.hitl.executor import ApprovedActionExecutor

    backend = _Backend()
    store = InMemoryPendingActionStore()
    request = store.create(
        _request(
            action_name="premature_payment",
            case="premature",
            action_args={
                "case": "premature",
                "company_code": "1000",
                "financial_transaction": "FT-001",
                "termination_date": "2026-07-01",
            },
            status="pending",
        )
    )
    approved = store.mark_status(request.pending_action_id, "approved")

    await ApprovedActionExecutor(backend, store).execute(approved)

    assert backend.terminate_calls == [approved.action_args]
    assert backend.decrease_calls == []


@pytest.mark.asyncio
async def test_refuses_non_approved_action() -> None:
    from app.changer.hitl.executor import ApprovedActionExecutor

    with pytest.raises(ValueError, match="not approved"):
        await ApprovedActionExecutor(_Backend(), InMemoryPendingActionStore()).execute(
            _request(status="pending")
        )


@pytest.mark.asyncio
async def test_does_not_mark_executed_when_backend_fails() -> None:
    from app.changer.hitl.executor import ApprovedActionExecutor

    store = InMemoryPendingActionStore()
    request = store.create(_request(status="pending"))
    approved = store.mark_status(request.pending_action_id, "approved")

    with pytest.raises(RuntimeError, match="backend failed"):
        await ApprovedActionExecutor(
            _Backend(error=RuntimeError("backend failed")), store
        ).execute(approved)

    assert store.get(approved.pending_action_id).status == "approved"

