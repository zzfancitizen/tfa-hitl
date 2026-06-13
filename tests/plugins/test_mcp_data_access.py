from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app.plugins.contracts import DataAccessPlugin
from app.plugins.mcp_data_access import McpDataAccessPlugin
from app.providers.mcp.client import McpClient
from app.providers.mcp.config import McpServerConfig
from app.providers.mcp.destination import DestinationBinding
from app.providers.mcp.server_handle import ServerHandle
from app.providers.mcp.tool_schema import McpToolSchema


def _fake_binding() -> DestinationBinding:
    return DestinationBinding(
        clientid="cid",
        clientsecret="csecret",
        url="https://auth.example.com",
        uri="https://dest.example.com",
    )


def _fake_server() -> McpServerConfig:
    return McpServerConfig(
        server_id="srv-123",
        # Single-server fixture: tests that need create_proposal_backend
        # require a TreaFinMCP_V2 handle, since the proposal backend reads
        # from V2 (multi-deal list_Financial_Transaction is V2-only). Tests
        # that exercise create_changer_backend additionally need a V4
        # handle (Stage 6 onwards McpChangerBackend takes a single
        # ``mcp_client`` pointing at V4 only).
        name="TreaFinMCP_V2",
        destination="MCP_HUB",
    )


def _fake_handle(
    cfg: McpServerConfig,
    *,
    schemas: tuple[McpToolSchema, ...] = (),
) -> ServerHandle:
    fake_client = MagicMock(spec=McpClient)
    fake_tools = []
    for s in schemas:
        t = MagicMock()
        t.name = f"mcp_{cfg.name}_{s.name}"
        fake_tools.append(t)
    return ServerHandle(
        config=cfg,
        client=fake_client,
        schemas=schemas,
        lc_tools=tuple(fake_tools),
    )


@pytest.fixture()
def _mock_mcp_infra(tmp_path: Path):
    cfg = _fake_server()
    handle = _fake_handle(cfg)
    with (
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
            return_value=_fake_binding(),
        ),
        patch(
            "app.plugins.mcp_data_access.build_server_handle",
            return_value=handle,
        ),
    ):
        yield


class TestMcpDataAccessPluginProtocol:
    @pytest.mark.usefixtures("_mock_mcp_infra")
    def test_satisfies_data_access_plugin_protocol(self) -> None:
        plugin = McpDataAccessPlugin()
        assert isinstance(plugin, DataAccessPlugin)

    @pytest.mark.usefixtures("_mock_mcp_infra")
    def test_proposal_backend_uses_mcp(self) -> None:
        from app.proposal.backend import ProposalBackend
        from app.proposal.utils.mcp_backend import McpProposalBackend

        plugin = McpDataAccessPlugin()
        backend = plugin.create_proposal_backend()
        assert isinstance(backend, McpProposalBackend)
        assert isinstance(backend, ProposalBackend)

    def test_changer_backend_returns_mcp_implementation(self) -> None:
        """create_changer_backend() MUST return McpChangerBackend (the
        Stage 4 V4 write path). MCP plugin and OData plugin share the
        ChangerBackend Protocol but their implementations live in
        separate modules and never delegate to each other."""
        from app.changer.backend import ChangerBackend
        from app.changer.utils.mcp_backend import McpChangerBackend
        from app.changer.utils.odata_backend import ODataChangerBackend

        v2_cfg = McpServerConfig(
            server_id="srv-v2",
            name="TreaFinMCP_V2",
            destination="MCP_HUB",
        )
        v4_cfg = McpServerConfig(
            server_id="srv-v4",
            name="TreaFinMCP_V4",
            destination="MCP_HUB",
        )
        v2_handle = _fake_handle(v2_cfg)
        v4_handle = _fake_handle(v4_cfg)

        def _dispatch(config: McpServerConfig, *, binding):
            return v2_handle if config.name == "TreaFinMCP_V2" else v4_handle

        with (
            patch(
                "app.plugins.mcp_data_access.load_mcp_servers",
                return_value=(v2_cfg, v4_cfg),
            ),
            patch(
                "app.plugins.mcp_data_access.load_destination_instance_name",
                return_value="cc3-708-trm",
            ),
            patch(
                "app.plugins.mcp_data_access.read_destination_binding",
                return_value=_fake_binding(),
            ),
            patch(
                "app.plugins.mcp_data_access.build_server_handle",
                side_effect=_dispatch,
            ),
        ):
            plugin = McpDataAccessPlugin()
            backend = plugin.create_changer_backend()

        assert isinstance(backend, McpChangerBackend)
        assert isinstance(backend, ChangerBackend)
        assert not isinstance(backend, ODataChangerBackend)

    def test_raises_without_servers(self) -> None:
        with (
            patch(
                "app.plugins.mcp_data_access.load_mcp_servers",
                return_value=(),
            ),
            patch(
                "app.plugins.mcp_data_access.load_destination_instance_name",
                return_value="cc3-708-trm",
            ),
        ):
            with pytest.raises(ValueError, match="No MCP servers"):
                McpDataAccessPlugin()


class TestMcpLangchainToolsExposure:
    """The plugin exposes a tuple of first-class LangChain tools built
    from each server's discovered MCP schemas. Tools are named
    ``mcp_<server>_<tool>`` and the union is cached after first call.
    """

    def test_mcp_langchain_tools_returns_one_tool_per_schema(self) -> None:
        cfg = _fake_server()
        schemas = (
            McpToolSchema(
                name="list_x",
                description="d1",
                input_schema={"type": "object", "properties": {}},
            ),
            McpToolSchema(
                name="get_metadata",
                description="d2",
                input_schema={"type": "object", "properties": {}},
            ),
        )
        handle = _fake_handle(cfg, schemas=schemas)
        with (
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
                return_value=_fake_binding(),
            ),
            patch(
                "app.plugins.mcp_data_access.build_server_handle",
                return_value=handle,
            ),
        ):
            plugin = McpDataAccessPlugin()
            tools = plugin.mcp_langchain_tools()

        assert len(tools) == 2
        names = {t.name for t in tools}
        assert names == {
            "mcp_TreaFinMCP_V2_list_x",
            "mcp_TreaFinMCP_V2_get_metadata",
        }

    def test_mcp_langchain_tools_caches_result(self) -> None:
        cfg = _fake_server()
        schemas = (
            McpToolSchema(
                name="list_x",
                description="d",
                input_schema={"type": "object", "properties": {}},
            ),
        )
        handle = _fake_handle(cfg, schemas=schemas)
        with (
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
                return_value=_fake_binding(),
            ),
            patch(
                "app.plugins.mcp_data_access.build_server_handle",
                return_value=handle,
            ),
        ):
            plugin = McpDataAccessPlugin()
            first = plugin.mcp_langchain_tools()
            second = plugin.mcp_langchain_tools()
        assert first is second
