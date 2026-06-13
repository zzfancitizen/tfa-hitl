from __future__ import annotations

from datetime import UTC, datetime
from threading import Lock
from typing import Protocol, runtime_checkable

from app.changer.hitl.types import HumanActionRequest, PendingActionStatus


class PendingActionStoreError(RuntimeError):
    pass


@runtime_checkable
class PendingActionStore(Protocol):
    def create(self, request: HumanActionRequest) -> HumanActionRequest:
        raise NotImplementedError

    def get(self, pending_action_id: str) -> HumanActionRequest | None:
        raise NotImplementedError

    def list_pending(self, context_id: str) -> tuple[HumanActionRequest, ...]:
        raise NotImplementedError

    def mark_status(
        self,
        pending_action_id: str,
        status: PendingActionStatus,
        *,
        expected_status: PendingActionStatus | None = None,
    ) -> HumanActionRequest:
        raise NotImplementedError


class InMemoryPendingActionStore:
    def __init__(self) -> None:
        self._actions: dict[str, HumanActionRequest] = {}
        self._lock = Lock()

    def create(self, request: HumanActionRequest) -> HumanActionRequest:
        with self._lock:
            now = _now_iso()
            for action in tuple(self._actions.values()):
                if not _same_authorization_scope(action, request):
                    continue
                if action.status != "pending":
                    continue
                self._actions[action.pending_action_id] = action.model_copy(
                    update={"status": "superseded", "updated_at": now}
                )
            self._actions[request.pending_action_id] = request
            return request

    def get(self, pending_action_id: str) -> HumanActionRequest | None:
        with self._lock:
            return self._actions.get(pending_action_id)

    def list_pending(self, context_id: str) -> tuple[HumanActionRequest, ...]:
        with self._lock:
            now = datetime.now(UTC)
            active: list[HumanActionRequest] = []
            for action in self._actions.values():
                if action.context_id != context_id:
                    continue
                if action.status != "pending":
                    continue
                if _is_expired(action, now):
                    self._actions[action.pending_action_id] = action.model_copy(
                        update={"status": "expired", "updated_at": _now_iso()}
                    )
                    continue
                active.append(action)
            return tuple(active)

    def mark_status(
        self,
        pending_action_id: str,
        status: PendingActionStatus,
        *,
        expected_status: PendingActionStatus | None = None,
    ) -> HumanActionRequest:
        with self._lock:
            action = self._actions.get(pending_action_id)
            if action is None:
                raise PendingActionStoreError(
                    f"pending action not found: {pending_action_id}"
                )
            if expected_status is not None and action.status != expected_status:
                raise PendingActionStoreError(
                    "pending action status mismatch: "
                    f"expected {expected_status}, got {action.status}"
                )
            updated = action.model_copy(
                update={"status": status, "updated_at": _now_iso()}
            )
            self._actions[pending_action_id] = updated
            return updated


def _same_authorization_scope(
    existing: HumanActionRequest, incoming: HumanActionRequest
) -> bool:
    return (
        existing.context_id == incoming.context_id
        and existing.action_name == incoming.action_name
        and existing.financial_transaction_number
        == incoming.financial_transaction_number
    )


def _is_expired(action: HumanActionRequest, now: datetime) -> bool:
    try:
        expires_at = datetime.fromisoformat(action.expires_at)
    except ValueError:
        return True
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    return expires_at <= now


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()
