from __future__ import annotations

from pathlib import Path

import pytest


class TestAgentToolExposureConfigSchema:
    """Stage 7 C1: per-agent MCP tool exposure config schema.

    `config/agent_tool_exposure.yaml` is the single source of truth for
    which subset of MCP-first-class tools each agent's LLM sees. It
    composes ON TOP of `config/mcp_servers.yaml`:
    - mcp_servers.yaml decides which MCP tools enter the LangChain factory
    - agent_tool_exposure.yaml decides which of those each agent sees
    """

    def test_load_returns_overrides_for_known_agents(self, tmp_path: Path) -> None:
        from app.common.utils.agent_tool_exposure import load_agent_tool_exposure

        yaml_text = """
agents:
  supervisor:
    mcp_tools:
      exclude:
        - get_metadata_sap_self
  proposal:
    mcp_tools: {}
  changer:
    mcp_tools: {}
"""
        yaml_path = tmp_path / "exposure.yaml"
        yaml_path.write_text(yaml_text, encoding="utf-8")

        overrides = load_agent_tool_exposure(yaml_path)
        assert "supervisor" in overrides.agents
        assert "proposal" in overrides.agents
        assert "changer" in overrides.agents
        assert overrides.agents["supervisor"].mcp_tools.exclude == (
            "get_metadata_sap_self",
        )
        assert overrides.agents["proposal"].mcp_tools.exclude == ()
        assert overrides.agents["changer"].mcp_tools.exclude == ()

    def test_unknown_agent_name_raises(self, tmp_path: Path) -> None:
        from app.common.utils.agent_tool_exposure import load_agent_tool_exposure

        yaml_text = """
agents:
  whatever_agent:
    mcp_tools:
      exclude:
        - get_metadata_sap_self
"""
        yaml_path = tmp_path / "exposure.yaml"
        yaml_path.write_text(yaml_text, encoding="utf-8")

        with pytest.raises(ValueError, match="unknown agent"):
            load_agent_tool_exposure(yaml_path)

    def test_missing_file_returns_empty_overrides(self, tmp_path: Path) -> None:
        from app.common.utils.agent_tool_exposure import load_agent_tool_exposure

        yaml_path = tmp_path / "does-not-exist.yaml"
        overrides = load_agent_tool_exposure(yaml_path)
        assert overrides.agents == {}

    def test_include_and_exclude_mutually_exclusive(self, tmp_path: Path) -> None:
        from app.common.utils.agent_tool_exposure import load_agent_tool_exposure

        yaml_text = """
agents:
  supervisor:
    mcp_tools:
      include: [a]
      exclude: [b]
"""
        yaml_path = tmp_path / "exposure.yaml"
        yaml_path.write_text(yaml_text, encoding="utf-8")

        with pytest.raises(ValueError, match="mutually exclusive"):
            load_agent_tool_exposure(yaml_path)


class TestFilterMcpTools:
    """`filter_mcp_tools` strips agent-specific MCP tools by stripping
    the `mcp_<server>_` prefix and matching the remainder against the
    agent's exclude / include list.
    """

    def _fake_tool(self, name: str):
        from unittest.mock import MagicMock

        t = MagicMock()
        t.name = name
        return t

    def test_exclude_strips_matching_tools(self) -> None:
        from app.common.utils.agent_tool_exposure import (
            AgentToolExposureConfig,
            AgentToolExposureOverrides,
            McpToolFilterConfig,
            filter_mcp_tools,
        )

        tools = (
            self._fake_tool("mcp_TreaFinMCP_V4_get_metadata_sap_self"),
            self._fake_tool("mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details"),
            self._fake_tool("mcp_TreaFinMCP_V2_list_Financial_Transaction"),
            self._fake_tool("change_amount_increase"),
        )
        overrides = AgentToolExposureOverrides(
            agents={
                "supervisor": AgentToolExposureConfig(
                    mcp_tools=McpToolFilterConfig(
                        exclude=(
                            "get_metadata_sap_self",
                            "get_InterestRateInstrument_Details",
                        )
                    )
                ),
            }
        )

        filtered = filter_mcp_tools(tools, agent_name="supervisor", overrides=overrides)
        names = [t.name for t in filtered]
        assert "mcp_TreaFinMCP_V4_get_metadata_sap_self" not in names
        assert "mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details" not in names
        assert "mcp_TreaFinMCP_V2_list_Financial_Transaction" in names
        assert "change_amount_increase" in names

    def test_no_overrides_returns_tools_unchanged(self) -> None:
        from app.common.utils.agent_tool_exposure import (
            AgentToolExposureOverrides,
            filter_mcp_tools,
        )

        tools = (
            self._fake_tool("mcp_TreaFinMCP_V4_get_metadata_sap_self"),
            self._fake_tool("change_amount_increase"),
        )
        overrides = AgentToolExposureOverrides(agents={})

        filtered = filter_mcp_tools(tools, agent_name="supervisor", overrides=overrides)
        assert tuple(t.name for t in filtered) == tuple(t.name for t in tools)

    def test_agent_with_empty_exclude_returns_tools_unchanged(self) -> None:
        from app.common.utils.agent_tool_exposure import (
            AgentToolExposureConfig,
            AgentToolExposureOverrides,
            McpToolFilterConfig,
            filter_mcp_tools,
        )

        tools = (
            self._fake_tool("mcp_TreaFinMCP_V4_get_metadata_sap_self"),
            self._fake_tool("change_amount_increase"),
        )
        overrides = AgentToolExposureOverrides(
            agents={
                "supervisor": AgentToolExposureConfig(mcp_tools=McpToolFilterConfig()),
            }
        )

        filtered = filter_mcp_tools(tools, agent_name="supervisor", overrides=overrides)
        assert tuple(t.name for t in filtered) == tuple(t.name for t in tools)

    def test_include_keeps_only_listed_tools(self) -> None:
        from app.common.utils.agent_tool_exposure import (
            AgentToolExposureConfig,
            AgentToolExposureOverrides,
            McpToolFilterConfig,
            filter_mcp_tools,
        )

        tools = (
            self._fake_tool("mcp_TreaFinMCP_V4_get_metadata_sap_self"),
            self._fake_tool("mcp_TreaFinMCP_V2_list_Financial_Transaction"),
            self._fake_tool("change_amount_increase"),
        )
        overrides = AgentToolExposureOverrides(
            agents={
                "proposal": AgentToolExposureConfig(
                    mcp_tools=McpToolFilterConfig(
                        include=("list_Financial_Transaction",)
                    )
                ),
            }
        )

        filtered = filter_mcp_tools(tools, agent_name="proposal", overrides=overrides)
        names = [t.name for t in filtered]
        # MCP tool not in include list dropped, non-MCP wrapper tool kept
        assert "mcp_TreaFinMCP_V2_list_Financial_Transaction" in names
        assert "mcp_TreaFinMCP_V4_get_metadata_sap_self" not in names
        assert "change_amount_increase" in names

    def test_unknown_agent_in_overrides_treated_as_no_filter(self) -> None:
        """`filter_mcp_tools` must NOT raise on unknown agent names at
        runtime — strict validation happens at load time. This keeps
        `provide(agent_name)` usable for any agent that wasn't listed
        in the yaml.
        """
        from app.common.utils.agent_tool_exposure import (
            AgentToolExposureOverrides,
            filter_mcp_tools,
        )

        tools = (
            self._fake_tool("mcp_TreaFinMCP_V4_get_metadata_sap_self"),
            self._fake_tool("change_amount_increase"),
        )
        overrides = AgentToolExposureOverrides(agents={})

        filtered = filter_mcp_tools(
            tools, agent_name="some_unknown_agent", overrides=overrides
        )
        assert tuple(t.name for t in filtered) == tuple(t.name for t in tools)


class TestProductionConfigYaml:
    """The shipped `config/agent_tool_exposure.yaml` is the source of
    truth for runtime per-agent tool filtering. Stage 7 C2: supervisor
    excludes 4 MCP read tools to enforce the pure-dispatcher boundary.
    """

    def _load_production(self):
        from app.common.utils.agent_tool_exposure import load_agent_tool_exposure

        repo_root = Path(__file__).resolve().parents[2]
        return load_agent_tool_exposure(
            repo_root / "config" / "agent_tool_exposure.yaml"
        )

    def test_production_yaml_exists_and_loads(self) -> None:
        overrides = self._load_production()
        assert "supervisor" in overrides.agents
        assert "proposal" in overrides.agents
        assert "changer" in overrides.agents

    def test_c2_supervisor_excludes_four_mcp_read_tools(self) -> None:
        """Stage 7 C2: supervisor is a pure dispatcher. The 4 MCP read
        tools (V2 list + 3 V4 reads) are filtered out so supervisor
        cannot self-service read queries."""
        overrides = self._load_production()
        assert overrides.agents["supervisor"].mcp_tools.exclude == (
            "list_Financial_Transaction",
            "get_InterestRateInstrument_Details",
            "get_metadata_sap_self",
            "list_MainFlow",
        )

    def test_c2_proposal_and_changer_have_no_overrides(self) -> None:
        overrides = self._load_production()
        assert overrides.agents["proposal"].mcp_tools.exclude == ()
        assert overrides.agents["proposal"].mcp_tools.include == ()
        assert overrides.agents["changer"].mcp_tools.exclude == ()
        assert overrides.agents["changer"].mcp_tools.include == ()
