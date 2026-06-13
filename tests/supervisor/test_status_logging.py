from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest.mock import MagicMock

REPO_ROOT = Path(__file__).resolve().parents[2]


def _make_mock_llm(responses: list[str]):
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


class SupervisorStreamStatusLoggingTests(unittest.IsolatedAsyncioTestCase):
    """Verify stream() logs agent.finished with the correct status field."""

    async def test_logs_awaiting_input_status(self) -> None:
        awaiting = json.dumps(
            {"status": "awaiting_input", "message": "Need company_code"}
        )
        llm = _make_mock_llm([awaiting])
        agent = _make_agent(llm)

        with self.assertLogs("app.supervisor.agent", level="INFO") as cm:
            _ = [e async for e in agent.stream("increase loan", "ctx-log-await")]

        finished_logs = [r for r in cm.records if r.message == "agent.finished"]
        self.assertEqual(len(finished_logs), 1)
        self.assertEqual(finished_logs[0].status, "awaiting_input")
        self.assertEqual(finished_logs[0].agent_name, "supervisor")

    async def test_logs_completed_status(self) -> None:
        normal = "Your proposal is ready."
        llm = _make_mock_llm([normal])
        agent = _make_agent(llm)

        with self.assertLogs("app.supervisor.agent", level="INFO") as cm:
            _ = [e async for e in agent.stream("show report", "ctx-log-done")]

        finished_logs = [r for r in cm.records if r.message == "agent.finished"]
        self.assertEqual(len(finished_logs), 1)
        self.assertEqual(finished_logs[0].status, "completed")

    async def test_logs_await_confirm_status(self) -> None:
        confirm = json.dumps({"status": "await_confirm", "message": "Please confirm"})
        llm = _make_mock_llm([confirm])
        agent = _make_agent(llm)

        with self.assertLogs("app.supervisor.agent", level="INFO") as cm:
            _ = [e async for e in agent.stream("confirm", "ctx-log-confirm")]

        finished_logs = [r for r in cm.records if r.message == "agent.finished"]
        self.assertEqual(len(finished_logs), 1)
        self.assertEqual(finished_logs[0].status, "await_confirm")

    async def test_no_agent_completed_log_exists(self) -> None:
        normal = "Done."
        llm = _make_mock_llm([normal])
        agent = _make_agent(llm)

        with self.assertLogs("app.supervisor.agent", level="INFO") as cm:
            _ = [e async for e in agent.stream("test", "ctx-log-none")]

        completed_logs = [r for r in cm.records if r.message == "agent.completed"]
        self.assertEqual(len(completed_logs), 0)


if __name__ == "__main__":
    unittest.main()
