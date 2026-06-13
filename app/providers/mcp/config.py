from __future__ import annotations

import logging
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict

logger = logging.getLogger(__name__)


class McpToolFilterConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    include: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()


class McpServerConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    server_id: str
    name: str
    enabled: bool = True
    destination: str = "MCP_HUB"
    tools: McpToolFilterConfig = McpToolFilterConfig()


def _parse_tool_filter(raw: object) -> McpToolFilterConfig:
    if not isinstance(raw, dict):
        return McpToolFilterConfig()
    include = tuple(raw.get("include") or ())
    exclude = tuple(raw.get("exclude") or ())
    return McpToolFilterConfig(include=include, exclude=exclude)


def load_mcp_overrides(yaml_path: Path) -> dict[str, McpToolFilterConfig]:
    """Load application-level overrides for MCP servers from a separate YAML.

    Returns a mapping of ``server_name -> McpToolFilterConfig`` for the
    ``tools`` field. Other override fields can be added here later.

    The override file is optional. When absent, returns an empty mapping
    (every server uses the schema defaults). When present but malformed
    or empty, also returns an empty mapping.
    """
    if not yaml_path.exists():
        logger.info(
            "mcp.config.overrides_absent",
            extra={"path": str(yaml_path)},
        )
        return {}

    with open(yaml_path) as f:
        raw = yaml.safe_load(f) or {}

    overrides_block = raw.get("overrides") or {}
    if not isinstance(overrides_block, dict):
        return {}

    result: dict[str, McpToolFilterConfig] = {}
    for server_name, override in overrides_block.items():
        if not isinstance(override, dict):
            continue
        result[server_name] = _parse_tool_filter(override.get("tools"))
    logger.info(
        "mcp.config.overrides_loaded",
        extra={"override_count": len(result), "names": list(result)},
    )
    return result


def load_mcp_servers(
    yaml_path: Path,
    *,
    overrides_path: Path | None = None,
) -> tuple[McpServerConfig, ...]:
    """Load MCP servers list from app.yaml (K8S deploy manifest), then apply
    application-level overrides from a separate config YAML.

    K8S CRD validation rejects unknown fields like ``tools`` on the deploy
    manifest, so application-only configuration (tool include/exclude
    filters) lives in a separate file (typically ``config/mcp_servers.yaml``).

    Strict validation: every override key must correspond to a server name
    declared in app.yaml. Unknown override names raise at startup to avoid
    silently dropped configuration.
    """
    if not yaml_path.exists():
        raise FileNotFoundError(f"app.yaml not found at {yaml_path}")

    with open(yaml_path) as f:
        app_config = yaml.safe_load(f)

    raw_servers = app_config.get("spec", {}).get("servers") or []
    enabled_raw = [s for s in raw_servers if s.get("enabled", True)]

    overrides = load_mcp_overrides(overrides_path) if overrides_path is not None else {}

    declared_names = {
        s.get("name") or f"mcp_server_{i}" for i, s in enumerate(enabled_raw)
    }
    unknown = set(overrides) - declared_names
    if unknown:
        raise ValueError(
            f"MCP override(s) reference unknown server name(s) {sorted(unknown)}. "
            f"Declared server names in app.yaml: {sorted(declared_names)}"
        )

    servers = tuple(
        McpServerConfig(
            server_id=s["id"],
            name=s.get("name", f"mcp_server_{i}"),
            enabled=s.get("enabled", True),
            destination=s.get("destination", "MCP_HUB"),
            tools=overrides.get(
                s.get("name", f"mcp_server_{i}"), McpToolFilterConfig()
            ),
        )
        for i, s in enumerate(enabled_raw)
    )
    logger.info(
        "mcp.config.loaded",
        extra={"server_count": len(servers)},
    )
    return servers


def load_destination_instance_name(yaml_path: Path) -> str:
    if not yaml_path.exists():
        raise FileNotFoundError(f"app.yaml not found at {yaml_path}")

    with open(yaml_path) as f:
        app_config = yaml.safe_load(f)

    requires = app_config.get("spec", {}).get("requires") or []
    for req in requires:
        if req.get("service") == "destination":
            name: str = req["name"]
            logger.info(
                "mcp.config.destination_instance",
                extra={"instance": name},
            )
            return name

    raise ValueError("No destination service instance found in app.yaml spec.requires")
