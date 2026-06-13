from __future__ import annotations

from app.common.backend import InstrumentReadBackend
from app.plugins.stub_data_access import StubDataAccessPlugin
from app.plugins.contracts import DataAccessPlugin
from app.proposal.backend import StubProposalBackend
from app.changer.backend import StubChangerBackend


class TestStubDataAccessPluginProtocol:
    def test_satisfies_protocol(self) -> None:
        assert isinstance(StubDataAccessPlugin(), DataAccessPlugin)

    def test_create_proposal_backend_returns_stub(self) -> None:
        backend = StubDataAccessPlugin().create_proposal_backend()
        assert isinstance(backend, StubProposalBackend)

    def test_create_changer_backend_returns_stub(self) -> None:
        backend = StubDataAccessPlugin().create_changer_backend()
        assert isinstance(backend, StubChangerBackend)

    def test_create_instrument_read_backend_returns_protocol_compatible(self) -> None:
        backend = StubDataAccessPlugin().create_instrument_read_backend()
        assert isinstance(backend, InstrumentReadBackend)
