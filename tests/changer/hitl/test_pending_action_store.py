from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.changer.hitl.store import (
    InMemoryPendingActionStore,
    PendingActionStoreError,
)
from app.changer.hitl.types import HumanActionRequest


def _iso(dt: datetime) -> str:
    return dt.isoformat()


def _request(
    *,
    pending_action_id: str = "pending-1",
    context_id: str = "ctx-1",
    financial_transaction_number: str = "FT-001",
    action_name: str = "change_amount_increase",
    case: str = "amount_increase",
    expires_delta: timedelta = timedelta(minutes=30),
) -> HumanActionRequest:
    now = datetime.now(UTC)
    return HumanActionRequest.model_validate(
        {
            "pending_action_id": pending_action_id,
            "context_id": context_id,
            "agent_name": "changer",
            "action_name": action_name,
            "case": case,
            "financial_transaction_number": financial_transaction_number,
            "display_summary": "Increase amount for FT-001",
            "action_args": {
                "case": case,
                "company_code": "1000",
                "financial_transaction": financial_transaction_number,
                "flow_type": "2100",
                "increase_amount": "500000.00",
                "currency_code": "EUR",
                "payment_date": "2026-06-15",
            },
            "status": "pending",
            "created_at": _iso(now),
            "updated_at": _iso(now),
            "expires_at": _iso(now + expires_delta),
            "created_by_message": "increase FT-001 by 500000",
        }
    )


def test_create_returns_pending_action() -> None:
    store = InMemoryPendingActionStore()
    created = store.create(_request())

    assert created.status == "pending"
    assert created.pending_action_id == "pending-1"


def test_list_pending_returns_only_active_pending_for_context() -> None:
    store = InMemoryPendingActionStore()
    active = store.create(_request(pending_action_id="active", context_id="ctx-1"))
    store.create(
        _request(
            pending_action_id="other-context",
            context_id="ctx-2",
            financial_transaction_number="FT-002",
        )
    )
    approved = store.create(
        _request(
            pending_action_id="approved",
            context_id="ctx-1",
            financial_transaction_number="FT-003",
        )
    )
    store.mark_status(approved.pending_action_id, "approved", expected_status="pending")
    store.create(
        _request(
            pending_action_id="expired",
            context_id="ctx-1",
            financial_transaction_number="FT-004",
            expires_delta=timedelta(minutes=-1),
        )
    )

    assert store.list_pending("ctx-1") == (active,)


def test_get_returns_exact_stored_model() -> None:
    store = InMemoryPendingActionStore()
    request = _request()

    store.create(request)

    assert store.get("pending-1") == request


@pytest.mark.parametrize("status", ["approved", "executed", "rejected", "superseded"])
def test_mark_status_changes_status_when_expected_status_matches(status: str) -> None:
    store = InMemoryPendingActionStore()
    store.create(_request())

    updated = store.mark_status("pending-1", status, expected_status="pending")

    assert updated.status == status
    assert store.get("pending-1") == updated


def test_mark_status_fails_closed_when_expected_status_differs() -> None:
    store = InMemoryPendingActionStore()
    store.create(_request())
    store.mark_status("pending-1", "approved", expected_status="pending")

    with pytest.raises(PendingActionStoreError):
        store.mark_status("pending-1", "executed", expected_status="pending")


def test_creating_same_context_action_and_transaction_supersedes_previous() -> None:
    store = InMemoryPendingActionStore()
    first = store.create(_request(pending_action_id="first"))
    second = store.create(_request(pending_action_id="second"))

    assert store.get(first.pending_action_id).status == "superseded"
    assert store.list_pending("ctx-1") == (second,)
