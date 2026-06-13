from __future__ import annotations

import os
from unittest.mock import patch

import pytest

from app.plugins.contracts import DataAccessPlugin, MemoryPlugin
from app.plugins.in_memory import InMemoryPlugin
from app.plugins.odata_data_access import EnvVarDataAccessPlugin
from app.plugins.resolver import resolve_data_access_plugin, resolve_memory_plugin
from app.plugins.stub_data_access import StubDataAccessPlugin


@pytest.fixture(autouse=True)
def _clear_resolver_cache() -> None:
    """Clear lru_cache between tests so each test resolves fresh."""
    resolve_data_access_plugin.cache_clear()
    resolve_memory_plugin.cache_clear()
    yield  # type: ignore[misc]
    resolve_data_access_plugin.cache_clear()
    resolve_memory_plugin.cache_clear()


class TestResolveDataAccessPlugin:
    def test_default_returns_odata_plugin(self) -> None:
        """Resolver default is 'odata' so unit tests and unconfigured dev
        environments gracefully degrade to stub backends. Production sets
        DATA_ACCESS_PLUGIN=mcp explicitly via app.yaml — that contract is
        pinned by tests/test_deployment_manifest.py (review H7).
        """
        with patch.dict(os.environ, {}, clear=True):
            plugin = resolve_data_access_plugin()
        assert isinstance(plugin, EnvVarDataAccessPlugin)
        assert isinstance(plugin, DataAccessPlugin)

    def test_explicit_odata_key_still_resolves(self) -> None:
        """OData plugin code is kept (cleanup is a separate task) but is no
        longer the recommended production setting. Explicit 'odata' resolves
        identically to the default."""
        with patch.dict(os.environ, {"DATA_ACCESS_PLUGIN": "odata"}, clear=True):
            plugin = resolve_data_access_plugin()
        assert isinstance(plugin, EnvVarDataAccessPlugin)

    def test_stub_key_returns_stub_plugin(self) -> None:
        with patch.dict(os.environ, {"DATA_ACCESS_PLUGIN": "stub"}, clear=True):
            plugin = resolve_data_access_plugin()
        assert isinstance(plugin, StubDataAccessPlugin)

    def test_unknown_key_raises(self) -> None:
        with patch.dict(os.environ, {"DATA_ACCESS_PLUGIN": "nonexistent"}, clear=True):
            with pytest.raises(ValueError, match="nonexistent"):
                resolve_data_access_plugin()

    def test_mcp_key_returns_mcp_plugin(self) -> None:
        from unittest.mock import MagicMock

        from app.providers.mcp.config import McpServerConfig
        from app.providers.mcp.destination import DestinationBinding
        from app.providers.mcp.server_handle import ServerHandle

        cfg = McpServerConfig(
            server_id="fd491d64", name="TreaFinMCP_V2", destination="MCP_HUB"
        )
        fake_handle = ServerHandle(
            config=cfg,
            client=MagicMock(),
            schemas=(),
            lc_tools=(),
        )
        with (
            patch.dict(
                os.environ,
                {"DATA_ACCESS_PLUGIN": "mcp"},
                clear=True,
            ),
            patch(
                "app.plugins.mcp_data_access.load_mcp_servers",
                return_value=(cfg,),
            ),
            patch(
                "app.plugins.mcp_data_access.load_destination_instance_name",
                return_value="cc3-708-trm",
            ),
            patch(
                "app.plugins.mcp_data_access.read_destination_binding",
                return_value=DestinationBinding(
                    clientid="cid",
                    clientsecret="csecret",
                    url="https://auth.example.com",
                    uri="https://dest.example.com",
                ),
            ),
            patch(
                "app.plugins.mcp_data_access.build_server_handle",
                return_value=fake_handle,
            ),
        ):
            plugin = resolve_data_access_plugin()
        from app.plugins.mcp_data_access import McpDataAccessPlugin

        assert isinstance(plugin, McpDataAccessPlugin)
        assert isinstance(plugin, DataAccessPlugin)

    def test_mcp_key_in_registry(self) -> None:
        from app.plugins.resolver import _DATA_ACCESS_PLUGINS

        assert "mcp" in _DATA_ACCESS_PLUGINS


class TestResolveMemoryPlugin:
    def test_default_returns_in_memory_plugin(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            plugin = resolve_memory_plugin()
        assert isinstance(plugin, InMemoryPlugin)
        assert isinstance(plugin, MemoryPlugin)

    def test_unknown_key_raises(self) -> None:
        with patch.dict(os.environ, {"MEMORY_PLUGIN": "nonexistent"}, clear=True):
            with pytest.raises(ValueError, match="nonexistent"):
                resolve_memory_plugin()

    def test_explicit_in_memory_key(self) -> None:
        with patch.dict(os.environ, {"MEMORY_PLUGIN": "in_memory"}, clear=True):
            plugin = resolve_memory_plugin()
        assert isinstance(plugin, InMemoryPlugin)

    def test_agent_memory_key_returns_agent_memory_plugin(self) -> None:
        from app.plugins.agent_memory import AgentMemoryPlugin

        with patch.dict(
            os.environ,
            {
                "MEMORY_PLUGIN": "agent_memory",
                "AGENT_MEMORY_BASE_URL": "http://test",
                "AGENT_MEMORY_TOKEN_URL": "http://test/token",
                "AGENT_MEMORY_CLIENT_ID": "test-id",
                "AGENT_MEMORY_CLIENT_SECRET": "test-secret",
            },
            clear=True,
        ):
            plugin = resolve_memory_plugin()
        assert isinstance(plugin, AgentMemoryPlugin)
        assert isinstance(plugin, MemoryPlugin)
