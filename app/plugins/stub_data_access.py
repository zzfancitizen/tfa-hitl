from __future__ import annotations

from app.changer.backend import ChangerBackend, StubChangerBackend
from app.common.backend import InstrumentReadBackend, StubInstrumentReadBackend
from app.proposal.backend import ProposalBackend, StubProposalBackend


class StubDataAccessPlugin:
    """Always returns stub backends. For tests and local development."""

    def create_proposal_backend(self) -> ProposalBackend:
        return StubProposalBackend()

    def create_changer_backend(self) -> ChangerBackend:
        return StubChangerBackend()

    def create_instrument_read_backend(self) -> InstrumentReadBackend:
        return StubInstrumentReadBackend()
