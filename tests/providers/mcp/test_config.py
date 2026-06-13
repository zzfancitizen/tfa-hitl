from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from app.providers.mcp.config import (
    McpServerConfig,
    load_destination_instance_name,
    load_mcp_overrides,
    load_mcp_servers,
)


def _write_yaml(path: Path, content: dict[str, object]) -> Path:
    yaml_path = path / "app.yaml"
    yaml_path.write_text(yaml.dump(content))
    return yaml_path


def _write_overrides(path: Path, content: dict[str, object]) -> Path:
    yaml_path = path / "mcp_servers.yaml"
    yaml_path.write_text(yaml.dump(content))
    return yaml_path


class TestMcpServerConfig:
    def test_is_frozen(self) -> None:
        config = McpServerConfig(
            server_id="abc-123",
            name="TestMCP",
        )
        with pytest.raises(Exception):
            config.server_id = "other"  # type: ignore[misc]

    def test_defaults(self) -> None:
        config = McpServerConfig(server_id="id", name="n")
        assert config.enabled is True
        assert config.destination == "MCP_HUB"

    def test_forbids_extra_fields(self) -> None:
        with pytest.raises(Exception):
            McpServerConfig(
                server_id="id",
                name="n",
                extra="nope",  # type: ignore[call-arg]
            )


class TestLoadMcpServers:
    def test_parses_enabled_servers(self, tmp_path: Path) -> None:
        yaml_path = _write_yaml(
            tmp_path,
            {
                "spec": {
                    "servers": [
                        {
                            "id": "srv-1",
                            "name": "Server1",
                            "enabled": True,
                            "destination": "MCP_HUB",
                        },
                        {
                            "id": "srv-2",
                            "name": "Server2",
                            "enabled": True,
                        },
                    ]
                }
            },
        )

        servers = load_mcp_servers(yaml_path)

        assert len(servers) == 2
        assert servers[0].server_id == "srv-1"
        assert servers[0].name == "Server1"
        assert servers[1].server_id == "srv-2"
        assert servers[1].destination == "MCP_HUB"

    def test_filters_disabled_servers(self, tmp_path: Path) -> None:
        yaml_path = _write_yaml(
            tmp_path,
            {
                "spec": {
                    "servers": [
                        {"id": "srv-1", "name": "Active", "enabled": True},
                        {"id": "srv-2", "name": "Disabled", "enabled": False},
                    ]
                }
            },
        )

        servers = load_mcp_servers(yaml_path)

        assert len(servers) == 1
        assert servers[0].name == "Active"

    def test_returns_empty_when_no_servers(self, tmp_path: Path) -> None:
        yaml_path = _write_yaml(tmp_path, {"spec": {}})

        servers = load_mcp_servers(yaml_path)

        assert servers == ()

    def test_returns_empty_when_servers_list_empty(self, tmp_path: Path) -> None:
        yaml_path = _write_yaml(tmp_path, {"spec": {"servers": []}})

        servers = load_mcp_servers(yaml_path)

        assert servers == ()

    def test_raises_on_missing_file(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            load_mcp_servers(tmp_path / "nonexistent.yaml")


class TestLoadDestinationInstanceName:
    def test_extracts_destination_instance_name(self, tmp_path: Path) -> None:
        yaml_path = _write_yaml(
            tmp_path,
            {
                "spec": {
                    "requires": [
                        {
                            "name": "cc3-708-trm",
                            "service": "destination",
                            "plan": "lite",
                        }
                    ]
                }
            },
        )

        name = load_destination_instance_name(yaml_path)

        assert name == "cc3-708-trm"

    def test_picks_first_destination_service(self, tmp_path: Path) -> None:
        yaml_path = _write_yaml(
            tmp_path,
            {
                "spec": {
                    "requires": [
                        {"name": "other-svc", "service": "xsuaa"},
                        {"name": "dest-inst", "service": "destination"},
                    ]
                }
            },
        )

        name = load_destination_instance_name(yaml_path)

        assert name == "dest-inst"

    def test_raises_when_no_destination_service(self, tmp_path: Path) -> None:
        yaml_path = _write_yaml(
            tmp_path,
            {"spec": {"requires": [{"name": "x", "service": "xsuaa"}]}},
        )

        with pytest.raises(ValueError, match="No destination service"):
            load_destination_instance_name(yaml_path)

    def test_raises_when_no_requires(self, tmp_path: Path) -> None:
        yaml_path = _write_yaml(tmp_path, {"spec": {}})

        with pytest.raises(ValueError, match="No destination service"):
            load_destination_instance_name(yaml_path)


class TestLoadMcpOverrides:
    def test_returns_empty_when_file_absent(self, tmp_path: Path) -> None:
        result = load_mcp_overrides(tmp_path / "missing.yaml")
        assert result == {}

    def test_returns_empty_when_overrides_block_missing(self, tmp_path: Path) -> None:
        path = _write_overrides(tmp_path, {})
        result = load_mcp_overrides(path)
        assert result == {}

    def test_parses_tool_include_filter(self, tmp_path: Path) -> None:
        path = _write_overrides(
            tmp_path,
            {
                "overrides": {
                    "TreaFinMCP_V4": {
                        "tools": {
                            "include": ["get_metadata_sap_self", "list_MainFlow"],
                        },
                    },
                },
            },
        )

        result = load_mcp_overrides(path)

        assert "TreaFinMCP_V4" in result
        f = result["TreaFinMCP_V4"]
        assert f.include == ("get_metadata_sap_self", "list_MainFlow")
        assert f.exclude == ()

    def test_parses_tool_exclude_filter(self, tmp_path: Path) -> None:
        path = _write_overrides(
            tmp_path,
            {
                "overrides": {
                    "TreaFinMCP_V2": {
                        "tools": {"exclude": ["unwanted_tool"]},
                    },
                },
            },
        )

        result = load_mcp_overrides(path)

        f = result["TreaFinMCP_V2"]
        assert f.include == ()
        assert f.exclude == ("unwanted_tool",)


class TestLoadMcpServersWithOverrides:
    def test_applies_override_to_matching_server(self, tmp_path: Path) -> None:
        app_path = _write_yaml(
            tmp_path,
            {
                "spec": {
                    "servers": [
                        {
                            "id": "v2-id",
                            "name": "TreaFinMCP_V2",
                            "destination": "MCP_HUB",
                        },
                        {
                            "id": "v4-id",
                            "name": "TreaFinMCP_V4",
                            "destination": "MCP_HUB",
                        },
                    ]
                }
            },
        )
        overrides_path = _write_overrides(
            tmp_path,
            {
                "overrides": {
                    "TreaFinMCP_V4": {
                        "tools": {
                            "include": ["get_InterestRateInstrument_Details"],
                        },
                    },
                },
            },
        )

        servers = load_mcp_servers(app_path, overrides_path=overrides_path)

        assert len(servers) == 2
        v2, v4 = servers
        assert v2.name == "TreaFinMCP_V2"
        assert v2.tools.include == ()
        assert v4.name == "TreaFinMCP_V4"
        assert v4.tools.include == ("get_InterestRateInstrument_Details",)

    def test_works_without_overrides_path(self, tmp_path: Path) -> None:
        app_path = _write_yaml(
            tmp_path,
            {
                "spec": {
                    "servers": [
                        {"id": "v2", "name": "TreaFinMCP_V2"},
                    ]
                }
            },
        )

        servers = load_mcp_servers(app_path)

        assert len(servers) == 1
        assert servers[0].tools.include == ()

    def test_works_when_overrides_file_absent(self, tmp_path: Path) -> None:
        app_path = _write_yaml(
            tmp_path,
            {
                "spec": {
                    "servers": [
                        {"id": "v2", "name": "TreaFinMCP_V2"},
                    ]
                }
            },
        )

        servers = load_mcp_servers(app_path, overrides_path=tmp_path / "absent.yaml")

        assert len(servers) == 1
        assert servers[0].tools.include == ()

    def test_raises_on_unknown_server_name_in_overrides(self, tmp_path: Path) -> None:
        app_path = _write_yaml(
            tmp_path,
            {
                "spec": {
                    "servers": [
                        {"id": "v2", "name": "TreaFinMCP_V2"},
                    ]
                }
            },
        )
        overrides_path = _write_overrides(
            tmp_path,
            {
                "overrides": {
                    "GhostServer": {
                        "tools": {"include": ["x"]},
                    },
                },
            },
        )

        with pytest.raises(ValueError, match="GhostServer"):
            load_mcp_servers(app_path, overrides_path=overrides_path)

    def test_disabled_server_excluded_from_strict_check(self, tmp_path: Path) -> None:
        # Disabled servers must not show up under "declared names" because they
        # are not constructed; an override targeting only a disabled server's
        # name should still raise (silent drop is the trap).
        app_path = _write_yaml(
            tmp_path,
            {
                "spec": {
                    "servers": [
                        {"id": "v2", "name": "Active", "enabled": True},
                        {"id": "v4", "name": "Inactive", "enabled": False},
                    ]
                }
            },
        )
        overrides_path = _write_overrides(
            tmp_path,
            {
                "overrides": {
                    "Inactive": {"tools": {"include": ["x"]}},
                },
            },
        )

        with pytest.raises(ValueError, match="Inactive"):
            load_mcp_servers(app_path, overrides_path=overrides_path)
