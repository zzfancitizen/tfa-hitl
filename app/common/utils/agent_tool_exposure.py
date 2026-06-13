"""Per-agent MCP tool exposure overrides.

This module is the loader and runtime filter for
``config/agent_tool_exposure.yaml`` — the application-level source of
truth for which subset of MCP-first-class LangChain tools each agent's
LLM sees.

Layered design (composes ON TOP of ``config/mcp_servers.yaml``):

- ``mcp_servers.yaml`` decides which MCP tools enter the LangChain
  factory at all (server-level include/exclude).
- ``agent_tool_exposure.yaml`` decides which of those tools each agent's
  LLM is exposed to (agent-level filter).

Strict validation: unknown agent names raise at load time. Filtering at
runtime is permissive — an agent name not listed in the overrides simply
gets the unfiltered tool set (this keeps the loader compatible with new
agents that haven't been wired in yet).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Sequence

import yaml
from langchain_core.tools import BaseTool
from pydantic import BaseModel, ConfigDict, model_validator

logger = logging.getLogger(__name__)


_KNOWN_AGENT_NAMES: frozenset[str] = frozenset({"supervisor", "proposal", "changer"})

_DEFAULT_CONFIG_PATH = (
    Path(__file__).resolve().parents[3] / "config" / "agent_tool_exposure.yaml"
)


class McpToolFilterConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    include: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _include_xor_exclude(self) -> "McpToolFilterConfig":
        if self.include and self.exclude:
            raise ValueError(
                "agent_tool_exposure: 'include' and 'exclude' are mutually exclusive"
            )
        return self


class AgentToolExposureConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    mcp_tools: McpToolFilterConfig = McpToolFilterConfig()


class AgentToolExposureOverrides(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    agents: dict[str, AgentToolExposureConfig] = {}


def _strip_mcp_prefix(tool_name: str) -> str | None:
    """Return the bare MCP tool name (e.g. ``get_metadata_sap_self``) by
    stripping the ``mcp_<server>_`` prefix. Returns ``None`` if the
    LangChain tool name does not match the MCP first-class naming
    convention (i.e. it's a wrapper @tool like ``change_amount_increase``).
    """
    if not tool_name.startswith("mcp_"):
        return None
    parts = tool_name.split("_", 2)
    if len(parts) < 3:
        return None
    rest = parts[2]
    server_split = rest.split("_", 1)
    if len(server_split) < 2:
        return None
    return server_split[1]


def _split_server_and_tool(tool_name: str) -> tuple[str, str] | None:
    """Helper returning (server_name, bare_tool_name) for MCP tools.
    Server name is everything between ``mcp_`` and the first ``_``
    that starts the bare tool name. Because real server names contain
    underscores too (e.g. ``TreaFinMCP_V4``), prefer matching against
    the suffix list at filter time rather than parsing structure.
    Currently only the suffix is needed.
    """
    bare = _strip_mcp_prefix(tool_name)
    if bare is None:
        return None
    return ("", bare)


def load_agent_tool_exposure(yaml_path: Path) -> AgentToolExposureOverrides:
    """Load per-agent MCP tool exposure overrides from a yaml file.

    Returns an empty overrides object when the file is absent (lets
    deployments opt out simply by deleting the file).

    Raises ``ValueError`` if the yaml lists an unknown agent name —
    this catches typos and config drift early.
    """
    if not yaml_path.exists():
        logger.info(
            "agent_tool_exposure.absent",
            extra={"path": str(yaml_path)},
        )
        return AgentToolExposureOverrides()

    with open(yaml_path, encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}

    agents_block = raw.get("agents") or {}
    if not isinstance(agents_block, dict):
        return AgentToolExposureOverrides()

    unknown = set(agents_block.keys()) - _KNOWN_AGENT_NAMES
    if unknown:
        raise ValueError(
            f"agent_tool_exposure: unknown agent name(s) {sorted(unknown)}. "
            f"Allowed: {sorted(_KNOWN_AGENT_NAMES)}"
        )

    agents: dict[str, AgentToolExposureConfig] = {}
    for agent_name, body in agents_block.items():
        if not isinstance(body, dict):
            agents[agent_name] = AgentToolExposureConfig()
            continue
        mcp_tools_raw = body.get("mcp_tools") or {}
        if not isinstance(mcp_tools_raw, dict):
            mcp_tools_raw = {}
        agents[agent_name] = AgentToolExposureConfig(
            mcp_tools=McpToolFilterConfig(
                include=tuple(mcp_tools_raw.get("include") or ()),
                exclude=tuple(mcp_tools_raw.get("exclude") or ()),
            )
        )

    overrides = AgentToolExposureOverrides(agents=agents)
    logger.info(
        "agent_tool_exposure.loaded",
        extra={
            "agents": list(overrides.agents.keys()),
            "supervisor_exclude_count": len(
                overrides.agents.get(
                    "supervisor", AgentToolExposureConfig()
                ).mcp_tools.exclude
            ),
        },
    )
    return overrides


def filter_mcp_tools(
    tools: Sequence[BaseTool],
    *,
    agent_name: str,
    overrides: AgentToolExposureOverrides,
) -> tuple[BaseTool, ...]:
    """Apply per-agent MCP tool filter.

    Non-MCP tools (wrapper @tools whose names do NOT start with
    ``mcp_<server>_``) pass through unchanged regardless of the filter.

    If ``agent_name`` is not in ``overrides.agents``, returns ``tools``
    unchanged. If the agent's filter is empty (no include, no exclude),
    returns ``tools`` unchanged.
    """
    cfg = overrides.agents.get(agent_name)
    if cfg is None:
        return tuple(tools)

    flt = cfg.mcp_tools
    if not flt.include and not flt.exclude:
        return tuple(tools)

    kept: list[BaseTool] = []
    for tool in tools:
        bare = _strip_mcp_prefix(tool.name)
        if bare is None:
            kept.append(tool)
            continue
        if flt.include:
            if bare in flt.include:
                kept.append(tool)
        elif flt.exclude:
            if bare not in flt.exclude:
                kept.append(tool)
        else:
            kept.append(tool)
    return tuple(kept)


import functools


_DEFAULT_CONFIG_PATH = (
    Path(__file__).resolve().parents[3] / "config" / "agent_tool_exposure.yaml"
)


@functools.lru_cache(maxsize=1)
def get_default_agent_tool_exposure() -> AgentToolExposureOverrides:
    """Load the production ``config/agent_tool_exposure.yaml`` once and
    cache the result. Each agent module calls this at tool-build time.
    """
    return load_agent_tool_exposure(_DEFAULT_CONFIG_PATH)
