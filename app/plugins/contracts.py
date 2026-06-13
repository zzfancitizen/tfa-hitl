from __future__ import annotations

from typing import Protocol, runtime_checkable

from langgraph.checkpoint.base import BaseCheckpointSaver

from app.changer.backend import ChangerBackend
from app.changer.hitl.store import PendingActionStore
from app.common.backend import InstrumentReadBackend
from app.common.types import CaseContext
from app.proposal.backend import ProposalBackend


@runtime_checkable
class DataAccessPlugin(Protocol):
    """Factory for data-access backends.

    Implementations decide HOW to connect (OData, MCP, stub, etc.).
    Agents receive the backends; they never resolve connectivity.
    """

    def create_proposal_backend(self) -> ProposalBackend: ...

    def create_changer_backend(self) -> ChangerBackend: ...

    def create_instrument_read_backend(self) -> InstrumentReadBackend: ...


@runtime_checkable
class ContextStore(Protocol):
    """Per-session context store for CaseContext objects."""

    def get(self, context_id: str) -> CaseContext | None: ...

    def set(self, context_id: str, ctx: CaseContext) -> None: ...

    def evict(self) -> int: ...


@runtime_checkable
class CheckpointEvictor(Protocol):
    """Eviction strategy for LangGraph checkpoint data."""

    def evict(self) -> int: ...


@runtime_checkable
class MemoryPlugin(Protocol):
    """Factory for memory subsystem components.

    Implementations decide HOW to store context and conversation history
    (in-memory, Redis, database, etc.). Agents receive the components;
    they never decide storage strategy.
    """

    def create_context_store(self) -> ContextStore: ...

    def create_checkpointer(self, *, namespace: str = "") -> BaseCheckpointSaver: ...

    def create_evictor(
        self, checkpointer: BaseCheckpointSaver
    ) -> CheckpointEvictor: ...

    def create_pending_action_store(self) -> PendingActionStore: ...
