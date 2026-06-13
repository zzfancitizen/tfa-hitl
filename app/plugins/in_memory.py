from __future__ import annotations

from typing import cast

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver

from app.changer.hitl.store import InMemoryPendingActionStore, PendingActionStore
from app.core.checkpoint_eviction import CheckpointEviction
from app.plugins.contracts import CheckpointEvictor, ContextStore
from app.core.context_store import CaseContextStore


class _FlushableMemorySaver(MemorySaver):
    """MemorySaver with no-op flush for sub-agent compatibility."""

    async def flush(self, thread_id: str | None = None) -> None:
        pass


class InMemoryPlugin:
    """Memory plugin backed by in-process data structures.

    Wraps existing CaseContextStore + MemorySaver + CheckpointEviction.
    """

    def __init__(self, *, context_ttl_seconds: float | None = None) -> None:
        self._context_ttl_seconds = context_ttl_seconds

    def create_context_store(self) -> ContextStore:
        if self._context_ttl_seconds is not None:
            return cast(
                ContextStore, CaseContextStore(ttl_seconds=self._context_ttl_seconds)
            )
        return cast(ContextStore, CaseContextStore())

    def create_checkpointer(self, *, namespace: str = "") -> BaseCheckpointSaver:
        return _FlushableMemorySaver()

    def create_evictor(self, checkpointer: BaseCheckpointSaver) -> CheckpointEvictor:
        if not isinstance(checkpointer, MemorySaver):
            raise TypeError(
                f"InMemoryPlugin evictor requires MemorySaver, "
                f"got {type(checkpointer).__name__}"
            )
        return cast(CheckpointEvictor, CheckpointEviction(checkpointer))

    def create_pending_action_store(self) -> PendingActionStore:
        return InMemoryPendingActionStore()
