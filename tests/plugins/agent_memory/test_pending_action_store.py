from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.changer.hitl.store import PendingActionStoreError
from app.changer.hitl.types import HumanActionRequest


def _request(pending_action_id: str = "pending-1") -> HumanActionRequest:
    now = datetime.now(UTC)
    return HumanActionRequest.model_validate(
        {
            "pending_action_id": pending_action_id,
            "context_id": "ctx-1",
            "agent_name": "changer",
            "action_name": "change_amount_increase",
            "case": "amount_increase",
            "financial_transaction_number": "FT-001",
            "display_summary": "Increase amount for FT-001",
            "action_args": {
                "case": "amount_increase",
                "company_code": "1000",
                "financial_transaction": "FT-001",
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


def _store(client: MagicMock):
    from app.plugins.agent_memory.pending_action_store import (
        AgentMemoryPendingActionStore,
    )

    return AgentMemoryPendingActionStore(
        client, agent_id="agent-1", invoker_id="invoker-1"
    )


def test_create_preserves_existing_metadata_keys() -> None:
    client = MagicMock()
    client.get_or_create_session = AsyncMock(return_value="session-123")
    client.get_session = AsyncMock(
        return_value={
            "id": "session-123",
            "metadata": json.dumps(
                {
                    "_context_id": "ctx-1",
                    "treasury_case_context": {"company_code": "1000"},
                }
            ),
        }
    )
    client.update_session = AsyncMock(return_value={})

    created = _store(client).create(_request())

    assert created.pending_action_id == "pending-1"
    updated_metadata = client.update_session.call_args.kwargs["metadata"]
    assert updated_metadata["_context_id"] == "ctx-1"
    assert updated_metadata["treasury_case_context"] == {"company_code": "1000"}
    assert "pending-1" in updated_metadata["treasury_pending_actions"]


def test_list_pending_reads_pending_actions_from_metadata() -> None:
    request = _request()
    client = MagicMock()
    client.get_or_create_session = AsyncMock(return_value="session-123")
    client.get_session = AsyncMock(
        return_value={
            "id": "session-123",
            "metadata": {
                "treasury_pending_actions": {
                    request.pending_action_id: request.model_dump()
                }
            },
        }
    )

    assert _store(client).list_pending("ctx-1") == (request,)


def test_mark_status_updates_metadata() -> None:
    request = _request()
    client = MagicMock()
    client.get_or_create_session = AsyncMock(return_value="session-123")
    client.get_session = AsyncMock(
        return_value={
            "id": "session-123",
            "metadata": {
                "treasury_pending_actions": {
                    request.pending_action_id: request.model_dump()
                }
            },
        }
    )
    client.update_session = AsyncMock(return_value={})

    store = _store(client)
    store.list_pending("ctx-1")
    updated = store.mark_status(
        request.pending_action_id, "approved", expected_status="pending"
    )

    assert updated.status == "approved"
    updated_metadata = client.update_session.call_args.kwargs["metadata"]
    assert (
        updated_metadata["treasury_pending_actions"][request.pending_action_id][
            "status"
        ]
        == "approved"
    )


def test_create_fails_closed_when_client_fails() -> None:
    client = MagicMock()
    client.get_or_create_session = AsyncMock(side_effect=RuntimeError("network"))

    with pytest.raises(PendingActionStoreError):
        _store(client).create(_request())
