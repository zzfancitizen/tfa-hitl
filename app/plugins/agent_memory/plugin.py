from __future__ import annotations

import logging
import os
from typing import cast

from langgraph.checkpoint.base import BaseCheckpointSaver

from app.plugins.agent_memory.client import AgentMemoryClient
from app.plugins.agent_memory.context_store import AgentMemoryContextStore
from app.plugins.agent_memory.evictor import AgentMemoryEvictor
from app.plugins.agent_memory.hybrid_checkpointer import HybridCheckpointer
from app.changer.hitl.store import PendingActionStore
from app.plugins.contracts import CheckpointEvictor, ContextStore

logger = logging.getLogger(__name__)


class AgentMemoryPlugin:
    """Memory plugin backed by SAP Agent Memory Service.

    Multi-pod safe: both CaseContext and chatHistory are stored
    in the external service. Used only by the supervisor agent.

    Requires environment variables:
    - AGENT_MEMORY_BASE_URL: Service base URL
    - AGENT_MEMORY_TOKEN_URL: OAuth2 token endpoint
    - AGENT_MEMORY_CLIENT_ID: OAuth2 client ID
    - AGENT_MEMORY_CLIENT_SECRET: OAuth2 client secret
    - AGENT_ID: Agent identifier
    - DEFAULT_INVOKER_ID: Default invoker identifier
    """

    def __init__(
        self,
        *,
        base_url: str | None = None,
        token_url: str | None = None,
        client_id: str | None = None,
        client_secret: str | None = None,
        agent_id: str | None = None,
        invoker_id: str | None = None,
        ttl_seconds: float | None = None,
    ) -> None:
        self._agent_id = agent_id or os.environ.get(
            "AGENT_ID", "treasury-transaction-agent"
        )
        self._invoker_id = invoker_id or os.environ.get(
            "DEFAULT_INVOKER_ID", "a2a-user"
        )
        self._ttl_seconds = ttl_seconds or float(
            os.environ.get("SESSION_TTL_SECONDS", "3600")
        )

        self._client = AgentMemoryClient(
            base_url=base_url,
            token_url=token_url,
            client_id=client_id,
            client_secret=client_secret,
        )

        logger.info(
            "plugin.initialized",
            extra={"plugin": "agent_memory", "agent_id": self._agent_id},
        )

    def create_context_store(self) -> ContextStore:
        return cast(
            ContextStore,
            AgentMemoryContextStore(self._client, self._agent_id, self._invoker_id),
        )

    def create_checkpointer(self, *, namespace: str = "") -> BaseCheckpointSaver:
        return HybridCheckpointer(
            self._client, self._agent_id, self._invoker_id, namespace=namespace
        )

    def create_evictor(self, checkpointer: BaseCheckpointSaver) -> CheckpointEvictor:
        return cast(
            CheckpointEvictor,
            AgentMemoryEvictor(self._client, self._agent_id, self._ttl_seconds),
        )

    def create_pending_action_store(self) -> PendingActionStore:
        from app.plugins.agent_memory.pending_action_store import (
            AgentMemoryPendingActionStore,
        )

        return cast(
            PendingActionStore,
            AgentMemoryPendingActionStore(
                self._client, self._agent_id, self._invoker_id
            ),
        )
