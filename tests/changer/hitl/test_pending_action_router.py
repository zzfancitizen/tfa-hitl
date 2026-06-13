from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.changer.hitl.types import HumanActionRequest


def _pending(
    pending_action_id: str = "pending-1",
    transaction: str = "FT-001",
) -> HumanActionRequest:
    now = datetime.now(UTC)
    return HumanActionRequest.model_validate(
        {
            "pending_action_id": pending_action_id,
            "context_id": "ctx-1",
            "agent_name": "changer",
            "action_name": "change_amount_increase",
            "case": "amount_increase",
            "financial_transaction_number": transaction,
            "display_summary": "summary",
            "action_args": {
                "case": "amount_increase",
                "company_code": "1000",
                "financial_transaction": transaction,
                "flow_type": "2100",
                "increase_amount": "500000.00",
                "currency_code": "EUR",
                "payment_date": "2026-06-15",
            },
            "status": "pending",
            "created_at": now.isoformat(),
            "updated_at": now.isoformat(),
            "expires_at": (now + timedelta(minutes=30)).isoformat(),
        }
    )


@pytest.mark.parametrize(
    "message",
    [
        "Approve FT-001",
        "确认交易号 FT-001",
        "FT-001 执行",
        "Oui, j'approuve FT-001",
    ],
)
def test_routes_clear_approval_with_transaction_anchor(message: str) -> None:
    from app.changer.hitl.router import route_pending_action_message

    decision = route_pending_action_message(message, (_pending(),))

    assert decision.kind == "approved"
    assert decision.pending_action_id == "pending-1"


@pytest.mark.parametrize("message", ["yes", "go ahead", "确认", "可以"])
def test_generic_approval_requires_transaction_anchor(message: str) -> None:
    from app.changer.hitl.router import route_pending_action_message

    decision = route_pending_action_message(message, (_pending(),))

    assert decision.kind == "needs_transaction_anchor"
    assert decision.pending_action_id is None


def test_wrong_transaction_does_not_approve() -> None:
    from app.changer.hitl.router import route_pending_action_message

    decision = route_pending_action_message("Approve FT-002", (_pending(),))

    assert decision.kind == "no_matching_transaction"
    assert decision.pending_action_id is None


def test_rejection_takes_precedence_over_approval() -> None:
    from app.changer.hitl.router import route_pending_action_message

    decision = route_pending_action_message("No, cancel FT-001", (_pending(),))

    assert decision.kind == "rejected"
    assert decision.pending_action_id == "pending-1"


def test_edit_request_does_not_approve() -> None:
    from app.changer.hitl.router import route_pending_action_message

    decision = route_pending_action_message(
        "FT-001 but change payment date to 2026-07-01", (_pending(),)
    )

    assert decision.kind == "edit_requested"
    assert decision.pending_action_id == "pending-1"


def test_question_does_not_approve() -> None:
    from app.changer.hitl.router import route_pending_action_message

    decision = route_pending_action_message(
        "FT-001 can you explain the payment date?", (_pending(),)
    )

    assert decision.kind == "question"
    assert decision.pending_action_id == "pending-1"


def test_multiple_pending_without_transaction_requires_anchor() -> None:
    from app.changer.hitl.router import route_pending_action_message

    decision = route_pending_action_message(
        "approve", (_pending("p1", "FT-001"), _pending("p2", "FT-002"))
    )

    assert decision.kind == "needs_transaction_anchor"
    assert decision.pending_action_id is None


def test_multiple_pending_with_one_transaction_routes_that_action() -> None:
    from app.changer.hitl.router import route_pending_action_message

    decision = route_pending_action_message(
        "approve FT-002", (_pending("p1", "FT-001"), _pending("p2", "FT-002"))
    )

    assert decision.kind == "approved"
    assert decision.pending_action_id == "p2"

