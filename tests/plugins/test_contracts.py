from __future__ import annotations

from app.changer.backend import ChangerBackend, StubChangerBackend
from app.common.backend import InstrumentReadBackend, StubInstrumentReadBackend
from app.core.checkpoint_eviction import CheckpointEviction
from app.plugins.contracts import (
    CheckpointEvictor,
    ContextStore,
    DataAccessPlugin,
    MemoryPlugin,
)
from app.proposal.backend import ProposalBackend, StubProposalBackend
from app.supervisor.agent import CaseContextStore
from langgraph.checkpoint.memory import MemorySaver


class TestDataAccessPluginProtocol:
    def test_protocol_is_runtime_checkable(self) -> None:
        class _Valid:
            def create_proposal_backend(self) -> ProposalBackend:
                return StubProposalBackend()

            def create_changer_backend(self) -> ChangerBackend:
                return StubChangerBackend()

            def create_instrument_read_backend(self) -> InstrumentReadBackend:
                return StubInstrumentReadBackend()

        assert isinstance(_Valid(), DataAccessPlugin)

    def test_missing_method_does_not_satisfy_protocol(self) -> None:
        class _Invalid:
            def create_proposal_backend(self) -> ProposalBackend:
                return StubProposalBackend()

        assert not isinstance(_Invalid(), DataAccessPlugin)


class TestContextStoreProtocol:
    def test_case_context_store_satisfies_protocol(self) -> None:
        store = CaseContextStore()
        assert isinstance(store, ContextStore)

    def test_unrelated_object_does_not_satisfy(self) -> None:
        assert not isinstance(object(), ContextStore)


class TestCheckpointEvictorProtocol:
    def test_checkpoint_eviction_satisfies_protocol(self) -> None:
        checkpointer = MemorySaver()
        evictor = CheckpointEviction(checkpointer)
        assert isinstance(evictor, CheckpointEvictor)


class TestMemoryPluginProtocol:
    def test_protocol_is_runtime_checkable(self) -> None:
        class _Valid:
            def create_context_store(self) -> ContextStore:
                return CaseContextStore()  # type: ignore[return-value]

            def create_checkpointer(self) -> MemorySaver:
                return MemorySaver()

            def create_evictor(self, checkpointer: MemorySaver) -> CheckpointEvictor:
                return CheckpointEviction(checkpointer)  # type: ignore[return-value]

            def create_dispatch_store(self):
                from app.core.distributed_dispatch import InMemoryDispatchStore

                return InMemoryDispatchStore()

            def create_pending_action_store(self):
                from app.changer.hitl.store import InMemoryPendingActionStore

                return InMemoryPendingActionStore()

        assert isinstance(_Valid(), MemoryPlugin)

    def test_missing_method_does_not_satisfy_protocol(self) -> None:
        class _Invalid:
            def create_context_store(self) -> ContextStore:
                return CaseContextStore()  # type: ignore[return-value]

        assert not isinstance(_Invalid(), MemoryPlugin)
