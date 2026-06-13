from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from app.providers.mcp.config import McpServerConfig, McpToolFilterConfig
from app.providers.mcp.destination import DestinationBinding
from app.providers.mcp.server_handle import ServerHandle
from app.providers.mcp.tool_schema import McpToolSchema


def _binding() -> DestinationBinding:
    return DestinationBinding(
        clientid="cid",
        clientsecret="csecret",
        url="https://auth.example.com",
        uri="https://dest.example.com",
    )


def _v2_config() -> McpServerConfig:
    return McpServerConfig(
        server_id="fd491d64",
        name="TreaFinMCP_V2",
        destination="MCP_HUB",
    )


def _v4_config() -> McpServerConfig:
    return McpServerConfig(
        server_id="3447f5ec",
        name="TreaFinMCP_V4",
        destination="MCP_HUB",
        tools=McpToolFilterConfig(
            include=("get_InterestRateInstrument_Details",),
        ),
    )


def _make_handle(
    config: McpServerConfig,
    *,
    schema_names: tuple[str, ...],
) -> ServerHandle:
    schemas = tuple(
        McpToolSchema(
            name=n,
            description="",
            input_schema={"type": "object", "properties": {}, "required": []},
        )
        for n in schema_names
    )
    fake_tool = MagicMock()
    fake_tools: list[MagicMock] = []
    for n in schema_names:
        t = MagicMock()
        t.name = f"mcp_{config.name}_{n}"
        fake_tools.append(t)
    return ServerHandle(
        config=config,
        client=MagicMock(),
        schemas=schemas,
        lc_tools=tuple(fake_tools),
    )


def _build_handle_dispatcher(
    *, v2_returns: ServerHandle | None, v4_returns: ServerHandle | None
):
    """Mock that routes build_server_handle by config.name."""

    def _dispatch(config: McpServerConfig, *, binding: DestinationBinding):
        if config.name == "TreaFinMCP_V2":
            return v2_returns
        if config.name == "TreaFinMCP_V4":
            return v4_returns
        raise AssertionError(f"unexpected server: {config.name}")

    return _dispatch


@pytest.fixture()
def _mock_two_servers():
    with (
        patch(
            "app.plugins.mcp_data_access.load_mcp_servers",
            return_value=(_v2_config(), _v4_config()),
        ),
        patch(
            "app.plugins.mcp_data_access.load_destination_instance_name",
            return_value="cc3-708-trm",
        ),
        patch(
            "app.plugins.mcp_data_access.read_destination_binding",
            return_value=_binding(),
        ),
    ):
        yield


class TestMultiServerRegistration:
    def test_two_healthy_servers_expose_union_of_tools(
        self, _mock_two_servers: None
    ) -> None:
        v2_handle = _make_handle(
            _v2_config(),
            schema_names=("list_Financial_Transaction", "get_metadata_MFT"),
        )
        v4_handle = _make_handle(
            _v4_config(),
            schema_names=("get_InterestRateInstrument_Details",),
        )
        with patch(
            "app.plugins.mcp_data_access.build_server_handle",
            side_effect=_build_handle_dispatcher(
                v2_returns=v2_handle, v4_returns=v4_handle
            ),
        ):
            from app.plugins.mcp_data_access import McpDataAccessPlugin

            plugin = McpDataAccessPlugin()
            tools = plugin.mcp_langchain_tools()

        names = {t.name for t in tools}
        assert names == {
            "mcp_TreaFinMCP_V2_list_Financial_Transaction",
            "mcp_TreaFinMCP_V2_get_metadata_MFT",
            "mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details",
        }

    def test_v4_unreachable_v2_still_works(self, _mock_two_servers: None) -> None:
        v2_handle = _make_handle(
            _v2_config(),
            schema_names=("list_Financial_Transaction",),
        )
        with patch(
            "app.plugins.mcp_data_access.build_server_handle",
            side_effect=_build_handle_dispatcher(v2_returns=v2_handle, v4_returns=None),
        ):
            from app.plugins.mcp_data_access import McpDataAccessPlugin

            plugin = McpDataAccessPlugin()
            tools = plugin.mcp_langchain_tools()

        names = {t.name for t in tools}
        assert names == {"mcp_TreaFinMCP_V2_list_Financial_Transaction"}

    def test_langchain_tools_caches_result(self, _mock_two_servers: None) -> None:
        v2_handle = _make_handle(
            _v2_config(),
            schema_names=("list_Financial_Transaction",),
        )
        v4_handle = _make_handle(
            _v4_config(),
            schema_names=("get_InterestRateInstrument_Details",),
        )
        with patch(
            "app.plugins.mcp_data_access.build_server_handle",
            side_effect=_build_handle_dispatcher(
                v2_returns=v2_handle, v4_returns=v4_handle
            ),
        ):
            from app.plugins.mcp_data_access import McpDataAccessPlugin

            plugin = McpDataAccessPlugin()
            first = plugin.mcp_langchain_tools()
            second = plugin.mcp_langchain_tools()

        assert first is second
