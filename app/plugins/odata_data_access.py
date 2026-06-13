from __future__ import annotations

import base64
import os

from app.changer.backend import ChangerBackend, StubChangerBackend
from app.common.backend import InstrumentReadBackend
from app.common.utils.destination import DestinationResolver
from app.proposal.backend import ProposalBackend, StubProposalBackend


def _resolve_destination_resolver() -> DestinationResolver | None:
    """Shared env-var waterfall. Returns None when no OData is configured."""
    odata_url = os.environ.get("SAP_ODATA_URL")
    if odata_url:
        from app.common.utils.destination import StaticDestinationResolver

        missing = [
            var
            for var in ("SAP_ODATA_USER", "SAP_ODATA_PASSWORD")
            if not os.environ.get(var)
        ]
        if missing:
            raise ValueError(
                f"SAP_ODATA_URL is set but missing required env vars: "
                f"{', '.join(missing)}"
            )
        user = os.environ["SAP_ODATA_USER"]
        password = os.environ["SAP_ODATA_PASSWORD"]
        token = base64.b64encode(f"{user}:{password}".encode()).decode()
        return StaticDestinationResolver(
            url=odata_url,
            headers={"Authorization": f"Basic {token}"},
        )

    proxy_url = os.environ.get("ODATA_PROXY_URL")
    if proxy_url:
        from app.common.utils.destination import TransparentProxyDestinationResolver

        return TransparentProxyDestinationResolver(proxy_url=proxy_url)

    instance = os.environ.get("ODATA_DESTINATION")
    if instance:
        from app.common.utils.destination import BtpDestinationResolver

        return BtpDestinationResolver(instance=instance)

    return None


class EnvVarDataAccessPlugin:
    """Data access via env-var-driven OData destination resolution.

    Reads SAP_ODATA_URL / ODATA_PROXY_URL / ODATA_DESTINATION at creation
    time and selects the appropriate destination resolver. Falls back to
    stub backends when no OData configuration is present.
    """

    def __init__(self) -> None:
        self._resolver = _resolve_destination_resolver()

    def create_proposal_backend(self) -> ProposalBackend:
        if self._resolver is None:
            return StubProposalBackend()
        from app.proposal.utils.odata_backend import ODataProposalBackend

        return ODataProposalBackend(destination_resolver=self._resolver)

    def create_changer_backend(self) -> ChangerBackend:
        if self._resolver is None:
            return StubChangerBackend()
        from app.changer.utils.odata_backend import ODataChangerBackend

        return ODataChangerBackend(destination_resolver=self._resolver)

    def create_instrument_read_backend(self) -> InstrumentReadBackend:

        if self._resolver is None:
            from app.common.backend import StubInstrumentReadBackend

            return StubInstrumentReadBackend()
        from app.changer.utils.odata_backend import ODataChangerBackend

        backend = ODataChangerBackend(destination_resolver=self._resolver)
        assert isinstance(backend, InstrumentReadBackend)
        return backend
