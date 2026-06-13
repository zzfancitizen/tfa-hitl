from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from app.common.types import AgentStatus

REPO_ROOT = Path(__file__).resolve().parents[2]


def _make_mock_llm(responses: list[str]):
    """Return a mock LLM that yields successive string responses."""
    from langchain_core.messages import AIMessage

    call_count = 0

    async def ainvoke(messages, **kwargs):
        nonlocal call_count
        msg = responses[call_count % len(responses)]
        call_count += 1
        return AIMessage(content=msg)

    mock = MagicMock()
    mock.ainvoke = ainvoke
    mock.bind_tools = MagicMock(return_value=mock)
    return mock


def _make_agent(llm):
    from app.supervisor.agent import SupervisorAgent
    from app.core.skill_loader import RuntimeSkillLoader

    app_dir = REPO_ROOT / "app"
    loader = RuntimeSkillLoader()
    loader.load_skill_roots(
        [
            ("supervisor_local", app_dir / "supervisor" / "skills"),
            ("shared", app_dir / "common" / "skills"),
        ]
    )
    return SupervisorAgent(llm=llm, skill_loader=loader)


class ExtractStatusFromTextTests(unittest.TestCase):
    """Unit tests for _extract_status_from_text pure function."""

    def _fn(self, text: str) -> AgentStatus | None:
        from app.supervisor.agent import _extract_status_from_text

        return _extract_status_from_text(text)

    def test_json_awaiting_input(self) -> None:
        payload = json.dumps({"status": "awaiting_input", "message": "Missing params"})
        self.assertEqual(self._fn(payload), AgentStatus.awaiting_input)

    def test_json_success_maps_to_completed(self) -> None:
        payload = json.dumps({"status": "success", "result": "done"})
        self.assertEqual(self._fn(payload), AgentStatus.completed)

    def test_json_error(self) -> None:
        payload = json.dumps({"status": "error", "message": "fail"})
        self.assertEqual(self._fn(payload), AgentStatus.error)

    def test_json_followup_maps_to_completed(self) -> None:
        payload = json.dumps({"status": "followup"})
        self.assertEqual(self._fn(payload), AgentStatus.completed)

    def test_plain_text_returns_none(self) -> None:
        self.assertIsNone(self._fn("Here is your treasury report."))

    def test_empty_string_returns_none(self) -> None:
        self.assertIsNone(self._fn(""))

    def test_embedded_json_in_markdown(self) -> None:
        text = (
            "The specialist returned:\n"
            '```json\n{"status": "awaiting_input", "missing": ["company_code"]}\n```'
        )
        self.assertEqual(self._fn(text), AgentStatus.awaiting_input)

    def test_json_await_confirm_maps_to_await_confirm(self) -> None:
        payload = json.dumps({"status": "await_confirm", "message": "Please confirm"})
        self.assertEqual(self._fn(payload), AgentStatus.await_confirm)

    def test_unknown_status_returns_none(self) -> None:
        payload = json.dumps({"status": "xyz_unknown"})
        self.assertIsNone(self._fn(payload))

    def test_json_without_status_key_returns_none(self) -> None:
        payload = json.dumps({"result": "ok"})
        self.assertIsNone(self._fn(payload))

    def test_awaiting_input_as_plain_substring_returns_none(self) -> None:
        self.assertIsNone(self._fn("The status is awaiting_input maybe."))

    def test_bare_json_embedded_in_markdown_text(self) -> None:
        text = (
            "I'm missing mandatory parameters.\n\n"
            "| Field | Status |\n|-------|--------|\n"
            "| company_code | Missing |\n\n"
            '{"status": "awaiting_input", "message": "Need company_code"}'
        )
        self.assertEqual(self._fn(text), AgentStatus.awaiting_input)

    def test_dispatch_wrapper_with_mixed_preview(self) -> None:
        preview = (
            "Missing parameters:\n\n"
            '{"status": "awaiting_input", "message": "Need company_code"}'
        )
        tool_output = json.dumps(
            {
                "dispatch_plan": {"target_agent_name": "proposal"},
                "preview": preview,
            }
        )
        self.assertEqual(self._fn(tool_output), AgentStatus.awaiting_input)


class ExtractAgentStatusTests(unittest.TestCase):
    """Unit tests for _extract_agent_status scanning graph messages."""

    def _fn(self, messages: list[object]) -> AgentStatus:
        from app.supervisor.agent import _extract_agent_status

        return _extract_agent_status(messages)

    def test_detects_awaiting_in_tool_message(self) -> None:
        from langchain_core.messages import AIMessage, ToolMessage

        tool_content = json.dumps(
            {
                "dispatch_plan": {"target_agent_name": "proposal"},
                "preview": '{"status": "awaiting_input", "message": "Need company_code"}',
            }
        )
        messages = [
            AIMessage(content="Let me dispatch this."),
            ToolMessage(content=tool_content, tool_call_id="tc-1"),
            AIMessage(content="The specialist needs more information from you."),
        ]
        self.assertEqual(self._fn(messages), AgentStatus.awaiting_input)

    def test_completed_when_no_status_in_any_message(self) -> None:
        from langchain_core.messages import AIMessage

        messages = [AIMessage(content="Here is your proposal result.")]
        self.assertEqual(self._fn(messages), AgentStatus.completed)

    def test_detects_awaiting_in_ai_message(self) -> None:
        from langchain_core.messages import AIMessage

        awaiting = json.dumps({"status": "awaiting_input", "message": "Missing params"})
        messages = [AIMessage(content=awaiting)]
        self.assertEqual(self._fn(messages), AgentStatus.awaiting_input)

    def test_handles_list_content_in_message(self) -> None:
        from langchain_core.messages import AIMessage

        messages = [
            AIMessage(
                content=[{"type": "text", "text": '{"status": "awaiting_input"}'}]
            ),
        ]
        self.assertEqual(self._fn(messages), AgentStatus.awaiting_input)

    def test_empty_messages_defaults_to_completed(self) -> None:
        self.assertEqual(self._fn([]), AgentStatus.completed)

    def test_scans_in_reverse_finds_latest_status(self) -> None:
        from langchain_core.messages import AIMessage

        old = json.dumps({"status": "awaiting_input", "message": "Need info"})
        new = json.dumps({"status": "success", "result": "done"})
        messages = [AIMessage(content=old), AIMessage(content=new)]
        self.assertEqual(self._fn(messages), AgentStatus.completed)

    def test_success_with_empty_proposal_returns_completed(self) -> None:
        from langchain_core.messages import AIMessage

        payload = json.dumps(
            {
                "status": "success",
                "proposal": [],
                "message": "No instruments matched.",
            }
        )
        messages = [AIMessage(content=payload)]
        self.assertEqual(self._fn(messages), AgentStatus.completed)


class StreamAwaitingInputTests(unittest.IsolatedAsyncioTestCase):
    """Integration tests: stream() must yield correct backward-compat dict keys."""

    async def test_stream_yields_require_user_input_when_awaiting(self) -> None:
        awaiting_response = json.dumps(
            {
                "status": "awaiting_input",
                "message": "Please provide company_code and product_type.",
            }
        )
        llm = _make_mock_llm([awaiting_response])
        agent = _make_agent(llm)

        events = [e async for e in agent.stream("Create a proposal", "ctx-await-001")]
        final = events[-1]

        self.assertEqual(final["status"], "awaiting_input")
        self.assertIn("company_code", final["content"])

    async def test_stream_yields_complete_when_not_awaiting(self) -> None:
        normal_response = "Your proposal has been created successfully."
        llm = _make_mock_llm([normal_response])
        agent = _make_agent(llm)

        events = [e async for e in agent.stream("Create a proposal", "ctx-normal-001")]
        final = events[-1]

        self.assertEqual(final["status"], "completed")

    async def test_stream_yields_require_user_input_with_embedded_json(self) -> None:
        embedded = (
            "The proposal agent needs more information:\n"
            '```json\n{"status": "awaiting_input", "missing": ["product_type"]}\n```'
        )
        llm = _make_mock_llm([embedded])
        agent = _make_agent(llm)

        events = [
            e async for e in agent.stream("Propose amount increase", "ctx-embed-001")
        ]
        final = events[-1]

        self.assertEqual(final["status"], "awaiting_input")

    async def test_second_turn_completes_after_first_turn_awaited(self) -> None:
        awaiting_response = json.dumps(
            {"status": "awaiting_input", "message": "Need company_code."}
        )
        normal_response = "Your proposal has been created successfully."
        llm = _make_mock_llm([awaiting_response, normal_response])
        agent = _make_agent(llm)

        ctx = "ctx-multiturn-001"

        events1 = [e async for e in agent.stream("Create a proposal", ctx)]
        self.assertEqual(events1[-1]["status"], "awaiting_input")

        events2 = [e async for e in agent.stream("Company code: 1000", ctx)]
        final = events2[-1]
        self.assertEqual(final["status"], "completed")

    async def test_stream_yields_complete_when_success_with_empty_proposal(
        self,
    ) -> None:
        empty_success = json.dumps(
            {
                "status": "success",
                "proposal": [],
                "proposalCase": "amount_increase",
                "message": "No instruments matched your criteria.",
            }
        )
        llm = _make_mock_llm([empty_success])
        agent = _make_agent(llm)

        events = [
            e
            async for e in agent.stream(
                "Increase EUR loan for company 1000", "ctx-empty-001"
            )
        ]
        final = events[-1]

        self.assertEqual(final["status"], "completed")

    async def test_stream_status_field_present(self) -> None:
        normal_response = "Done."
        llm = _make_mock_llm([normal_response])
        agent = _make_agent(llm)

        events = [e async for e in agent.stream("Test", "ctx-status-001")]
        working = events[0]
        final = events[-1]

        self.assertEqual(working["status"], "working")
        self.assertEqual(final["status"], "completed")

    async def test_stream_yields_await_confirm_status(self) -> None:
        confirm_response = json.dumps(
            {
                "status": "await_confirm",
                "message": "Please confirm the amount increase of 500000 EUR.",
            }
        )
        llm = _make_mock_llm([confirm_response])
        agent = _make_agent(llm)

        events = [e async for e in agent.stream("Increase loan", "ctx-confirm-001")]
        final = events[-1]

        self.assertEqual(final["status"], "await_confirm")
        self.assertIn("500000", final["content"])


if __name__ == "__main__":
    unittest.main()
