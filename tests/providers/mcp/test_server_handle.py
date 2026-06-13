from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.providers.mcp.config import McpServerConfig, McpToolFilterConfig
from app.providers.mcp.server_handle import ServerHandle, build_server_handle
from app.providers.mcp.tool_schema import McpToolSchema


def _v2_config(**overrides: Any) -> McpServerConfig:
    base = {
        "server_id": "fd491d64-5723-4f17-892d-d61c444b3a8a",
        "name": "TreaFinMCP_V2",
        "enabled": True,
        "destination": "MCP_HUB",
    }
    base.update(overrides)
    return McpServerConfig(**base)


def _two_schemas() -> tuple[McpToolSchema, ...]:
    return (
        McpToolSchema(
            name="list_Financial_Transaction",
            description="list deals",
            input_schema={"type": "object", "properties": {}, "required": []},
        ),
        McpToolSchema(
            name="get_metadata_MFT",
            description="metadata",
            input_schema={"type": "object", "properties": {}, "required": []},
        ),
    )


class TestMcpToolFilterConfig:
    def test_defaults_to_empty_filters(self) -> None:
        f = McpToolFilterConfig()
        assert f.include == ()
        assert f.exclude == ()

    def test_is_frozen(self) -> None:
        f = McpToolFilterConfig(include=("a",))
        with pytest.raises(Exception):
            f.include = ("b",)  # type: ignore[misc]

    def test_forbids_extra_fields(self) -> None:
        with pytest.raises(Exception):
            McpToolFilterConfig(unknown="x")  # type: ignore[call-arg]


class TestServerConfigCarriesToolFilter:
    def test_default_filter_is_empty(self) -> None:
        cfg = _v2_config()
        assert cfg.tools.include == ()
        assert cfg.tools.exclude == ()

    def test_can_construct_with_include(self) -> None:
        cfg = McpServerConfig(
            server_id="x",
            name="X",
            tools=McpToolFilterConfig(include=("a", "b")),
        )
        assert cfg.tools.include == ("a", "b")


class TestBuildServerHandle:
    def test_returns_none_when_disabled(self) -> None:
        cfg = _v2_config(enabled=False)
        handle = build_server_handle(cfg, binding=MagicMock())
        assert handle is None

    def test_returns_handle_when_discover_succeeds(self) -> None:
        cfg = _v2_config()
        schemas = _two_schemas()

        with (
            patch("app.providers.mcp.server_handle.McpClient") as MockClient,
            patch("app.providers.mcp.server_handle.DestinationTokenProvider"),
        ):
            instance = MockClient.return_value
            instance.discover_tools_isolated = AsyncMock(return_value=schemas)

            handle = build_server_handle(cfg, binding=MagicMock())

        assert isinstance(handle, ServerHandle)
        assert handle.config is cfg
        assert handle.schemas == schemas
        assert len(handle.lc_tools) == 2

    def test_returns_none_on_discover_exception(self) -> None:
        cfg = _v2_config()

        with (
            patch("app.providers.mcp.server_handle.McpClient") as MockClient,
            patch("app.providers.mcp.server_handle.DestinationTokenProvider"),
        ):
            instance = MockClient.return_value
            instance.discover_tools_isolated = AsyncMock(
                side_effect=RuntimeError("server unreachable")
            )

            handle = build_server_handle(cfg, binding=MagicMock())

        assert handle is None

    def test_applies_include_filter(self) -> None:
        cfg = _v2_config(
            tools=McpToolFilterConfig(include=("list_Financial_Transaction",)),
        )
        schemas = _two_schemas()

        with (
            patch("app.providers.mcp.server_handle.McpClient") as MockClient,
            patch("app.providers.mcp.server_handle.DestinationTokenProvider"),
        ):
            instance = MockClient.return_value
            instance.discover_tools_isolated = AsyncMock(return_value=schemas)

            handle = build_server_handle(cfg, binding=MagicMock())

        assert handle is not None
        kept = {s.name for s in handle.schemas}
        assert kept == {"list_Financial_Transaction"}
        assert len(handle.lc_tools) == 1
        assert handle.lc_tools[0].name == "mcp_TreaFinMCP_V2_list_Financial_Transaction"

    def test_applies_exclude_filter(self) -> None:
        cfg = _v2_config(
            tools=McpToolFilterConfig(exclude=("get_metadata_MFT",)),
        )
        schemas = _two_schemas()

        with (
            patch("app.providers.mcp.server_handle.McpClient") as MockClient,
            patch("app.providers.mcp.server_handle.DestinationTokenProvider"),
        ):
            instance = MockClient.return_value
            instance.discover_tools_isolated = AsyncMock(return_value=schemas)

            handle = build_server_handle(cfg, binding=MagicMock())

        assert handle is not None
        kept = {s.name for s in handle.schemas}
        assert kept == {"list_Financial_Transaction"}

    def test_include_takes_precedence_over_exclude(self) -> None:
        cfg = _v2_config(
            tools=McpToolFilterConfig(
                include=("list_Financial_Transaction", "get_metadata_MFT"),
                exclude=("get_metadata_MFT",),
            ),
        )
        schemas = _two_schemas()

        with (
            patch("app.providers.mcp.server_handle.McpClient") as MockClient,
            patch("app.providers.mcp.server_handle.DestinationTokenProvider"),
        ):
            instance = MockClient.return_value
            instance.discover_tools_isolated = AsyncMock(return_value=schemas)

            handle = build_server_handle(cfg, binding=MagicMock())

        assert handle is not None
        kept = {s.name for s in handle.schemas}
        assert kept == {"list_Financial_Transaction", "get_metadata_MFT"}

    def test_unknown_include_name_silently_skipped(self) -> None:
        cfg = _v2_config(
            tools=McpToolFilterConfig(
                include=("list_Financial_Transaction", "does_not_exist"),
            ),
        )
        schemas = _two_schemas()

        with (
            patch("app.providers.mcp.server_handle.McpClient") as MockClient,
            patch("app.providers.mcp.server_handle.DestinationTokenProvider"),
        ):
            instance = MockClient.return_value
            instance.discover_tools_isolated = AsyncMock(return_value=schemas)

            handle = build_server_handle(cfg, binding=MagicMock())

        assert handle is not None
        kept = {s.name for s in handle.schemas}
        assert kept == {"list_Financial_Transaction"}

    def test_handle_is_frozen(self) -> None:
        cfg = _v2_config()
        schemas = _two_schemas()

        with (
            patch("app.providers.mcp.server_handle.McpClient") as MockClient,
            patch("app.providers.mcp.server_handle.DestinationTokenProvider"),
        ):
            instance = MockClient.return_value
            instance.discover_tools_isolated = AsyncMock(return_value=schemas)

            handle = build_server_handle(cfg, binding=MagicMock())

        assert handle is not None
        with pytest.raises(Exception):
            handle.schemas = ()  # type: ignore[misc]
