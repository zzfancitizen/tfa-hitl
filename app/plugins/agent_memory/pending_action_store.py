from __future__ import annotations

import asyncio
import concurrent.futures
import json
from collections.abc import Coroutine, Mapping
from datetime import UTC, datetime
from typing import TYPE_CHECKING, TypeVar

from app.changer.hitl.store import PendingActionStoreError
from app.changer.hitl.types import HumanActionRequest, PendingActionStatus

if TYPE_CHECKING:
    from app.plugins.agent_memory.client import AgentMemoryClient

_PENDING_ACTIONS_KEY = "treasury_pending_actions"
_T = TypeVar("_T")


class AgentMemoryPendingActionStore:
    """PendingActionStore backed by Agent Memory Sessions.metadata.

    Agent Memory gives cross-pod visibility for pending actions. It does not
    provide a distributed lock or exactly-once execution guarantee in phase 1.
    """

    def __init__(
        self,
        client: AgentMemoryClient,
        agent_id: str,
        invoker_id: str,
        *,
        namespace: str = "",
    ) -> None:
        self._client = client
        self._agent_id = agent_id
        self._invoker_id = invoker_id
        self._namespace = namespace
        self._pending_context_cache: dict[str, str] = {}

    def _scoped_id(self, context_id: str) -> str:
        if self._namespace:
            return f"{self._namespace}:{context_id}"
        return context_id

    def create(self, request: HumanActionRequest) -> HumanActionRequest:
        return self._run_async(self._create_async(request))

    async def _create_async(self, request: HumanActionRequest) -> HumanActionRequest:
        try:
            session_id, metadata = await self._load_metadata(request.context_id)
            actions = _pending_actions_from_metadata(metadata)
            now = _now_iso()
            for action_id, raw_action in tuple(actions.items()):
                if not isinstance(raw_action, dict):
                    continue
                action = HumanActionRequest.model_validate(raw_action)
                if not _same_authorization_scope(action, request):
                    continue
                if action.status != "pending":
                    continue
                actions[action_id] = action.model_copy(
                    update={"status": "superseded", "updated_at": now}
                ).model_dump()
            actions[request.pending_action_id] = request.model_dump()
            metadata[_PENDING_ACTIONS_KEY] = actions
            await self._client.update_session(session_id, metadata=metadata)
            self._pending_context_cache[request.pending_action_id] = request.context_id
            return request
        except PendingActionStoreError:
            raise
        except Exception as exc:
            raise PendingActionStoreError("failed to create pending action") from exc

    def get(self, pending_action_id: str) -> HumanActionRequest | None:
        context_id = self._pending_context_cache.get(pending_action_id)
        if context_id is None:
            return None
        pending = self.list_pending(context_id)
        for action in pending:
            if action.pending_action_id == pending_action_id:
                return action
        return None

    def list_pending(self, context_id: str) -> tuple[HumanActionRequest, ...]:
        return self._run_async(self._list_pending_async(context_id))

    async def _list_pending_async(
        self, context_id: str
    ) -> tuple[HumanActionRequest, ...]:
        try:
            session_id, metadata = await self._load_metadata(context_id)
            actions = _pending_actions_from_metadata(metadata)
            now = datetime.now(UTC)
            active: list[HumanActionRequest] = []
            changed = False
            for action_id, raw_action in tuple(actions.items()):
                if not isinstance(raw_action, dict):
                    continue
                action = HumanActionRequest.model_validate(raw_action)
                self._pending_context_cache[action.pending_action_id] = context_id
                if action.status != "pending":
                    continue
                if _is_expired(action, now):
                    actions[action_id] = action.model_copy(
                        update={"status": "expired", "updated_at": _now_iso()}
                    ).model_dump()
                    changed = True
                    continue
                active.append(action)
            if changed:
                metadata[_PENDING_ACTIONS_KEY] = actions
                await self._client.update_session(session_id, metadata=metadata)
            return tuple(active)
        except PendingActionStoreError:
            raise
        except Exception as exc:
            raise PendingActionStoreError("failed to list pending actions") from exc

    def mark_status(
        self,
        pending_action_id: str,
        status: PendingActionStatus,
        *,
        expected_status: PendingActionStatus | None = None,
    ) -> HumanActionRequest:
        return self._run_async(
            self._mark_status_async(
                pending_action_id, status, expected_status=expected_status
            )
        )

    async def _mark_status_async(
        self,
        pending_action_id: str,
        status: PendingActionStatus,
        *,
        expected_status: PendingActionStatus | None = None,
    ) -> HumanActionRequest:
        context_id = self._pending_context_cache.get(pending_action_id)
        if context_id is None:
            raise PendingActionStoreError(
                f"pending action context not loaded: {pending_action_id}"
            )
        try:
            session_id, metadata = await self._load_metadata(context_id)
            actions = _pending_actions_from_metadata(metadata)
            raw_action = actions.get(pending_action_id)
            if not isinstance(raw_action, dict):
                raise PendingActionStoreError(
                    f"pending action not found: {pending_action_id}"
                )
            action = HumanActionRequest.model_validate(raw_action)
            if expected_status is not None and action.status != expected_status:
                raise PendingActionStoreError(
                    "pending action status mismatch: "
                    f"expected {expected_status}, got {action.status}"
                )
            updated = action.model_copy(
                update={"status": status, "updated_at": _now_iso()}
            )
            actions[pending_action_id] = updated.model_dump()
            metadata[_PENDING_ACTIONS_KEY] = actions
            await self._client.update_session(session_id, metadata=metadata)
            return updated
        except PendingActionStoreError:
            raise
        except Exception as exc:
            raise PendingActionStoreError("failed to update pending action") from exc

    async def _load_metadata(self, context_id: str) -> tuple[str, dict[str, object]]:
        session_id = await self._client.get_or_create_session(
            self._scoped_id(context_id), self._agent_id, self._invoker_id
        )
        session = await self._client.get_session(session_id)
        return session_id, _metadata_from_session(session)

    def _run_async(self, coro: Coroutine[object, object, _T]) -> _T:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(coro)
        with concurrent.futures.ThreadPoolExecutor() as pool:
            return pool.submit(asyncio.run, coro).result()


def _metadata_from_session(session: Mapping[str, object] | None) -> dict[str, object]:
    if not session:
        return {}
    raw_metadata = session.get("metadata")
    if isinstance(raw_metadata, dict):
        return dict(raw_metadata)
    if isinstance(raw_metadata, str) and raw_metadata.strip():
        parsed = json.loads(raw_metadata)
        if isinstance(parsed, dict):
            return dict(parsed)
    return {}


def _pending_actions_from_metadata(
    metadata: Mapping[str, object],
) -> dict[str, object]:
    raw_actions = metadata.get(_PENDING_ACTIONS_KEY)
    if isinstance(raw_actions, dict):
        return dict(raw_actions)
    return {}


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

