from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock

import pytest


class TestChangerAgentInit:
    def test_initializes_with_stub_backend(self) -> None:
        from app.changer.backend import StubChangerBackend

        from app.changer.agent import ChangerAgent

        agent = ChangerAgent(
            llm=MagicMock(),
            backend=StubChangerBackend(),
        )
        assert isinstance(agent.backend, StubChangerBackend)

    def test_build_tools_returns_common_plus_changer_tools(self) -> None:
        from app.changer.backend import StubChangerBackend

        from app.changer.agent import ChangerAgent

        agent = ChangerAgent(
            llm=MagicMock(),
            backend=StubChangerBackend(),
        )
        tool_names = [t.name for t in agent.tools]
        assert len(agent.tools) == 6
        assert "load_skill_body" in tool_names
        assert "load_skill_reference" in tool_names
        assert "run_python_sandbox" in tool_names
        assert "fetch_instrument_details" in tool_names
        assert "change_amount_increase" in tool_names
        assert "premature_payment" in tool_names

    def test_agent_name_is_changer(self) -> None:
        from app.changer.backend import StubChangerBackend

        from app.changer.agent import ChangerAgent

        agent = ChangerAgent(
            llm=MagicMock(),
            backend=StubChangerBackend(),
        )
        assert "Change Dealer" in agent.system_prompt

    def test_prompt_contains_never_guess_rule(self) -> None:
        from app.changer.backend import StubChangerBackend

        from app.changer.agent import ChangerAgent

        agent = ChangerAgent(
            llm=MagicMock(),
            backend=StubChangerBackend(),
        )
        prompt_lower = agent.system_prompt.lower()
        assert "never guess" in prompt_lower or "never fabricate" in prompt_lower
        assert "awaiting_input" in agent.system_prompt

    def test_build_skill_loader_has_shared_skills(self) -> None:
        from app.changer.backend import StubChangerBackend

        from app.changer.agent import ChangerAgent

        agent = ChangerAgent(
            llm=MagicMock(),
            backend=StubChangerBackend(),
        )
        descriptors = agent.skill_loader.list_skill_descriptors()
        skill_names = [d.skill_name for d in descriptors]
        assert "python-sandbox" in skill_names
        assert "business-cases" in skill_names


class TestChangerAgentRun:
    @pytest.mark.asyncio
    async def test_run_returns_structured_response(self) -> None:
        from app.changer.backend import StubChangerBackend
        from app.changer.types import ChangerResponse

        mock_response = ChangerResponse(
            status="success", message="done", changeCase="amount_increase"
        )
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {
            "messages": [MagicMock(content="fallback")],
            "structured_response": mock_response,
        }

        from app.changer.agent import ChangerAgent

        agent = ChangerAgent(
            llm=MagicMock(),
            backend=StubChangerBackend(),
        )
        agent.graph = mock_graph

        result = await agent.run("test request", "ctx-001")
        assert '"success"' in result
        assert '"done"' in result

    @pytest.mark.asyncio
    async def test_run_falls_back_to_raw_content(self) -> None:
        from app.changer.backend import StubChangerBackend

        last_msg = MagicMock()
        last_msg.content = "raw fallback text"
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {
            "messages": [last_msg],
            "structured_response": None,
        }

        from app.changer.agent import ChangerAgent

        agent = ChangerAgent(
            llm=MagicMock(),
            backend=StubChangerBackend(),
        )
        agent.graph = mock_graph

        result = await agent.run("test request", "ctx-002")
        parsed = json.loads(result)
        assert parsed["status"] == "awaiting_input"
        assert parsed["changeCase"] == "out_of_scope"
        assert parsed["message"] == "raw fallback text"

    @pytest.mark.asyncio
    async def test_run_propagates_exceptions(self) -> None:
        from app.changer.backend import StubChangerBackend

        mock_graph = AsyncMock()
        mock_graph.ainvoke.side_effect = RuntimeError("boom")

        from app.changer.agent import ChangerAgent

        agent = ChangerAgent(
            llm=MagicMock(),
            backend=StubChangerBackend(),
        )
        agent.graph = mock_graph

        with pytest.raises(RuntimeError, match="boom"):
            await agent.run("test", "ctx-003")

    @pytest.mark.asyncio
    async def test_run_accepts_case_context(self) -> None:
        from app.changer.backend import StubChangerBackend
        from app.common.types import CaseContext

        ctx = CaseContext(
            fields={"company_code": "1000", "increase_amount": "500000.00"}
        )
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {
            "messages": [MagicMock(content="done")],
            "structured_response": None,
        }

        from app.changer.agent import ChangerAgent

        agent = ChangerAgent(
            llm=MagicMock(),
            backend=StubChangerBackend(),
        )
        agent.graph = mock_graph

        result = await agent.run("book it", "ctx-004", case_context=ctx)
        assert isinstance(result, str)

    @pytest.mark.asyncio
    async def test_run_case_context_defaults_to_none(self) -> None:
        from app.changer.backend import StubChangerBackend

        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {
            "messages": [MagicMock(content="done")],
            "structured_response": None,
        }

        from app.changer.agent import ChangerAgent

        agent = ChangerAgent(
            llm=MagicMock(),
            backend=StubChangerBackend(),
        )
        agent.graph = mock_graph

        result = await agent.run("book it", "ctx-005")
        assert isinstance(result, str)

    @pytest.mark.asyncio
    async def test_run_injects_case_context_into_human_message(self) -> None:
        from app.changer.backend import StubChangerBackend
        from app.common.types import CaseContext

        ctx = CaseContext(fields={"company_code": "1000", "currency_code": "EUR"})
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {
            "messages": [MagicMock(content="done")],
            "structured_response": None,
        }

        from app.changer.agent import ChangerAgent

        agent = ChangerAgent(
            llm=MagicMock(),
            backend=StubChangerBackend(),
        )
        agent.graph = mock_graph

        await agent.run("book it", "ctx-inject-001", case_context=ctx)

        call_args = mock_graph.ainvoke.call_args
        messages = call_args[0][0]["messages"]
        content = messages[0].content
        assert "[Case Context]" in content
        assert "company_code: 1000" in content
        assert "currency_code: EUR" in content
        assert "book it" in content

    @pytest.mark.asyncio
    async def test_run_no_preamble_when_context_empty(self) -> None:
        from app.changer.backend import StubChangerBackend
        from app.common.types import CaseContext

        ctx = CaseContext()
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {
            "messages": [MagicMock(content="done")],
            "structured_response": None,
        }

        from app.changer.agent import ChangerAgent

        agent = ChangerAgent(
            llm=MagicMock(),
            backend=StubChangerBackend(),
        )
        agent.graph = mock_graph

        await agent.run("book it", "ctx-empty-001", case_context=ctx)

        call_args = mock_graph.ainvoke.call_args
        messages = call_args[0][0]["messages"]
        content = messages[0].content
        assert "[Case Context]" not in content
        assert content == "book it"

    @pytest.mark.asyncio
    async def test_run_no_preamble_when_context_none(self) -> None:
        from app.changer.backend import StubChangerBackend

        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {
            "messages": [MagicMock(content="done")],
            "structured_response": None,
        }

        from app.changer.agent import ChangerAgent

        agent = ChangerAgent(
            llm=MagicMock(),
            backend=StubChangerBackend(),
        )
        agent.graph = mock_graph

        await agent.run("book it", "ctx-none-001")

        call_args = mock_graph.ainvoke.call_args
        messages = call_args[0][0]["messages"]
        content = messages[0].content
        assert "[Case Context]" not in content
        assert content == "book it"


class TestChangerReceivesV4FirstClassTools:
    """Stage 4 / Commit 1: changer must retrieve mcp_langchain_tools from
    the data-access plugin and surface them to the LLM. Previously only
    proposal did this; changer was locked to V2 via the facade.
    """

    def _patched_agent(self):
        from langchain_core.tools import StructuredTool
        from pydantic import BaseModel
        from unittest.mock import patch

        from app.changer.backend import StubChangerBackend
        from app.changer.agent import ChangerAgent

        def _fake_v4_tool(name: str) -> StructuredTool:
            async def _noop() -> str:
                return "{}"

            class _NoArgs(BaseModel):
                pass

            return StructuredTool.from_function(
                coroutine=_noop,
                name=name,
                description=f"Stub for {name}",
                args_schema=_NoArgs,
            )

        fake_plugin = MagicMock()
        fake_plugin.mcp_langchain_tools.return_value = (
            _fake_v4_tool("mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details"),
            _fake_v4_tool("mcp_TreaFinMCP_V4_get_metadata_sap_self"),
        )
        fake_plugin.create_changer_backend.return_value = StubChangerBackend()

        with patch(
            "app.plugins.resolver.resolve_data_access_plugin",
            return_value=fake_plugin,
        ):
            return ChangerAgent(llm=MagicMock(), backend=StubChangerBackend())

    def test_v4_get_details_tool_present(self) -> None:
        agent = self._patched_agent()
        names = [t.name for t in agent.tools]

        assert "mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details" in names

    def test_v4_metadata_tool_present(self) -> None:
        agent = self._patched_agent()
        names = [t.name for t in agent.tools]

        assert "mcp_TreaFinMCP_V4_get_metadata_sap_self" in names

    def test_facade_absent(self) -> None:
        agent = self._patched_agent()
        names = [t.name for t in agent.tools]

        assert "query_instrument_data" not in names

    def test_fetch_instrument_details_absent_in_mcp_mode(self) -> None:
        """Stage 6: when ``mcp_langchain_tools`` is non-empty
        (MCP mode), ``create_common_tool_provider`` MUST NOT inject the
        legacy ``fetch_instrument_details`` @tool. The V4 first-class
        ``mcp_TreaFinMCP_V4_get_InterestRateInstrument_Details`` is the
        only read path in MCP mode."""
        agent = self._patched_agent()
        names = [t.name for t in agent.tools]

        assert "fetch_instrument_details" not in names
