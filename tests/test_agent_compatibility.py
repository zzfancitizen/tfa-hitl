from __future__ import annotations

import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
AGENT_FILE = REPO_ROOT / "app" / "agent.py"


class AgentCompatibilityTests(unittest.TestCase):
    def test_agent_wrapper_points_to_supervisor_runtime(self) -> None:
        content = AGENT_FILE.read_text(encoding="utf-8")
        self.assertIn("from app.supervisor.agent import SupervisorAgent", content)
        self.assertIn("class SampleAgent(SupervisorAgent):", content)


if __name__ == "__main__":
    unittest.main()
