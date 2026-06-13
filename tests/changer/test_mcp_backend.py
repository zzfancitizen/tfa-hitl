from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from app.changer.backend import ChangerBackend
from app.providers.mcp.client import McpClient


def _make_mcp_client(*, return_value: str = "{}") -> McpClient:
    client = MagicMock(spec=McpClient)
    client.call_tool = AsyncMock(return_value=return_value)
    return client


def _make_backend(*, client=None):
    """Build an McpChangerBackend with the single V4 mcp_client.

    Stage 6 collapsed the V2/V4 dual-client constructor: write paths
    (create_MainFlow + action_Terminate) all run on V4 transport.
    """
    from app.changer.utils.mcp_backend import McpChangerBackend

    return McpChangerBackend(mcp_client=client or _make_mcp_client())


class TestMcpChangerBackendProtocol:
    def test_implements_changer_backend(self) -> None:
        backend = _make_backend()
        assert isinstance(backend, ChangerBackend)
