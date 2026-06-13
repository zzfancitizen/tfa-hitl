from __future__ import annotations

import logging
from collections.abc import Mapping
from pathlib import Path

from langchain_core.tools import BaseTool

from app.changer.backend import ChangerBackend
from app.common.backend import InstrumentReadBackend
from app.proposal.backend import ProposalBackend
from app.providers.mcp.client import McpClient
from app.providers.mcp.config import load_destination_instance_name, load_mcp_servers
from app.providers.mcp.destination import read_destination_binding
from app.providers.mcp.server_handle import ServerHandle, build_server_handle
from app.providers.mcp.tool_schema import McpToolSchema

logger = logging.getLogger(__name__)

_APP_YAML_PATH = Path(__file__).resolve().parent.parent.parent / "app.yaml"
_MCP_OVERRIDES_PATH = (
    Path(__file__).resolve().parent.parent.parent / "config" / "mcp_servers.yaml"
)


class McpDataAccessPlugin:
    def __init__(self) -> None:
        configs = load_mcp_servers(_APP_YAML_PATH, overrides_path=_MCP_OVERRIDES_PATH)
        if not configs:
            raise ValueError("No MCP servers configured in app.yaml spec.servers")

        instance_name = load_destination_instance_name(_APP_YAML_PATH)
        binding = read_destination_binding(instance_name)

        handles_by_name: dict[str, ServerHandle] = {}
        for cfg in configs:
            handle = build_server_handle(cfg, binding=binding)
            if handle is not None:
                handles_by_name[cfg.name] = handle

        self._handles_by_name = handles_by_name
        self._cached_lc_tools: tuple[BaseTool, ...] | None = None

        logger.info(
            "plugin.mcp.created",
            extra={
                "configured_count": len(configs),
                "active_count": len(handles_by_name),
                "active_servers": list(handles_by_name),
            },
        )

    def mcp_clients_by_server(self) -> Mapping[str, McpClient]:
        return {name: h.client for name, h in self._handles_by_name.items()}

    def mcp_tool_schemas_by_server(
        self,
    ) -> Mapping[str, tuple[McpToolSchema, ...]]:
        return {name: h.schemas for name, h in self._handles_by_name.items()}

    def mcp_langchain_tools(self) -> tuple[BaseTool, ...]:
        """Return the union of first-class LangChain tools across all
        active MCP servers. Tools are named ``mcp_<server>_<tool>`` so
        the multi-server union has no name collisions.
        """
        if self._cached_lc_tools is not None:
            return self._cached_lc_tools

        all_tools: list[BaseTool] = []
        for handle in self._handles_by_name.values():
            all_tools.extend(handle.lc_tools)
        self._cached_lc_tools = tuple(all_tools)
        return self._cached_lc_tools

    def create_proposal_backend(self) -> ProposalBackend:
        from app.proposal.utils.mcp_backend import McpProposalBackend

        return McpProposalBackend()

    def create_changer_backend(self) -> ChangerBackend:
        # ChangerBackend Protocol is shared with the OData REST plugin,
        # but the implementation lives in a separate module
        # (app.changer.utils.mcp_backend.McpChangerBackend). The MCP
        # plugin never delegates to OData REST — write paths go through
        # V4 create_MainFlow.
        return self._build_mcp_changer_backend()

    def create_instrument_read_backend(self) -> InstrumentReadBackend:
        # McpChangerBackend implements both ChangerBackend and
        # InstrumentReadBackend Protocols; the read backend factory
        # returns the same MCP-only implementation.
        return self._build_mcp_changer_backend()

    def _build_mcp_changer_backend(self):
        from app.changer.utils.mcp_backend import McpChangerBackend

        v4_handle = self._handles_by_name.get("TreaFinMCP_V4")
        if v4_handle is None:
            raise RuntimeError(
                "McpChangerBackend requires TreaFinMCP_V4 handle; "
                f"active servers: {list(self._handles_by_name)}"
            )
        return McpChangerBackend(mcp_client=v4_handle.client)
