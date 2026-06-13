from __future__ import annotations

from langchain_core.tools import BaseTool

from app.common.backend import InstrumentReadBackend
from app.common.tools.fetch_instrument_details_tool import (
    create_fetch_instrument_details_tool,
)
from app.common.tools.python_sandbox_tool import create_python_sandbox_tool
from app.common.tools.skill_tools import (
    create_load_skill_body_tool,
    create_load_skill_reference_tool,
)
from app.common.utils.agent_tool_exposure import (
    AgentToolExposureOverrides,
    filter_mcp_tools,
)
from app.core.skill_loader import RuntimeSkillLoader
from app.core.tool_registry import ToolProvider
from app.guardrails.enforcer import Enforcer


def create_common_tool_provider(
    skill_loader: RuntimeSkillLoader,
    *,
    enforcer: Enforcer | None = None,
    instrument_read_backend: InstrumentReadBackend | None = None,
    mcp_langchain_tools: tuple[BaseTool, ...] = (),
    agent_tool_exposure: AgentToolExposureOverrides | None = None,
) -> ToolProvider:
    """Build the agent-shared base tool tuple.

    Stage 4: query_instrument_data facade has been retired. V4 first-class
    tools (`mcp_TreaFinMCP_V4_*`) flow exclusively through the
    ``mcp_langchain_tools`` parameter. The legacy ``mcp_client`` /
    ``mcp_tool_schemas`` kwargs are gone — they only ever fed the deleted
    facade. ``instrument_read_backend`` is kept as a non-MCP fallback so
    stub / OData environments still expose ``fetch_instrument_details``.

    Stage 7 C1: ``agent_tool_exposure`` is the per-agent MCP tool filter
    loaded from ``config/agent_tool_exposure.yaml``. When supplied, MCP
    tools are filtered on a per-agent basis before being returned. When
    ``None`` (default), no filtering — backward compatible.
    """

    def provide(*, agent_name: str) -> tuple[BaseTool, ...]:
        base: tuple[BaseTool, ...] = (
            create_load_skill_body_tool(skill_loader, agent_name=agent_name),
            create_load_skill_reference_tool(skill_loader, agent_name=agent_name),
            create_python_sandbox_tool(agent_name=agent_name, enforcer=enforcer),
        )
        if instrument_read_backend is not None and not mcp_langchain_tools:
            base = base + (
                create_fetch_instrument_details_tool(
                    instrument_read_backend,
                    agent_name=agent_name,
                    enforcer=enforcer,
                ),
            )
        agent_mcp_tools = mcp_langchain_tools
        if agent_tool_exposure is not None:
            agent_mcp_tools = filter_mcp_tools(
                mcp_langchain_tools,
                agent_name=agent_name,
                overrides=agent_tool_exposure,
            )
        return base + agent_mcp_tools

    return provide
