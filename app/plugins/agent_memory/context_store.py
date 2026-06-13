from __future__ import annotations

import asyncio
import json
import logging
from typing import TYPE_CHECKING, Any

from app.common.types import CaseContext

if TYPE_CHECKING:
    from app.plugins.agent_memory.client import AgentMemoryClient

logger = logging.getLogger(__name__)

_CASE_CONTEXT_KEY = "treasury_case_context"


class AgentMemoryContextStore:
    """ContextStore backed by Agent Memory Sessions.metadata.

    Stores CaseContext under a dedicated namespace key to coexist
    with memoryGeneration config.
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

    def _scoped_id(self, context_id: str) -> str:
        if self._namespace:
            return f"{self._namespace}:{context_id}"
        return context_id

    def get(self, context_id: str) -> CaseContext | None:
        return self._run_async(self._get_async(context_id))

    async def _get_async(self, context_id: str) -> CaseContext | None:
        try:
            session_id = await self._client.get_or_create_session(
                self._scoped_id(context_id), self._agent_id, self._invoker_id
            )
            session = await self._client.get_session(session_id)
            if not session or not session.get("metadata"):
                return None

            raw_metadata = session["metadata"]
            if isinstance(raw_metadata, dict):
                metadata = raw_metadata
            elif isinstance(raw_metadata, str):
                try:
                    metadata = json.loads(raw_metadata)
                except json.JSONDecodeError:
                    logger.warning(
                        "context_store.invalid_metadata_json",
                        extra={"context_id": context_id},
                    )
                    return None
            else:
                return None

            case_ctx_data = metadata.get(_CASE_CONTEXT_KEY)
            if case_ctx_data is None:
                logger.debug(
                    "context_store.get_empty",
                    extra={"context_id": context_id},
                )
                return None
            logger.info(
                "context_store.get_ok",
                extra={"context_id": context_id},
            )
            return CaseContext(fields=case_ctx_data)
        except Exception:
            logger.warning("context_store.get_failed", exc_info=True)
            return None

    def set(self, context_id: str, ctx: CaseContext) -> None:
        self._run_async(self._set_async(context_id, ctx))

    async def _set_async(self, context_id: str, ctx: CaseContext) -> None:
        try:
            session_id = await self._client.get_or_create_session(
                self._scoped_id(context_id), self._agent_id, self._invoker_id
            )
            session = await self._client.get_session(session_id)

            existing_metadata: dict[str, Any] = {}
            if session and session.get("metadata"):
                raw_metadata = session["metadata"]
                if isinstance(raw_metadata, dict):
                    existing_metadata = raw_metadata
                elif isinstance(raw_metadata, str):
                    try:
                        existing_metadata = json.loads(raw_metadata)
                    except json.JSONDecodeError:
                        existing_metadata = {}

            existing_metadata[_CASE_CONTEXT_KEY] = ctx.fields

            await self._client.update_session(session_id, metadata=existing_metadata)
            logger.info(
                "context_store.set_ok",
                extra={"context_id": context_id, "session_id": session_id},
            )
        except Exception:
            logger.error("context_store.set_failed", exc_info=True)

    def evict(self) -> int:
        return 0

    def _run_async(self, coro: Any) -> Any:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(coro)
        else:
            import concurrent.futures

            with concurrent.futures.ThreadPoolExecutor() as pool:
                return pool.submit(asyncio.run, coro).result()
