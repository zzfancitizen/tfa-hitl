from __future__ import annotations

import unittest

from app.common.tools import (
    create_load_skill_body_tool,
    create_load_skill_reference_tool,
)
from app.core.skill_loader import RuntimeSkillLoader


def _build_loader_with_stub_skill() -> RuntimeSkillLoader:
    import tempfile
    from pathlib import Path

    tmp = tempfile.mkdtemp()
    skill_dir = Path(tmp) / "stub_skill"
    skill_dir.mkdir()
    (skill_dir / "SKILL.md").write_text(
        "---\nname: stub_skill\ndescription: stub\n---\nBody content."
    )
    ref_dir = skill_dir / "references"
    ref_dir.mkdir()
    (ref_dir / "ref.md").write_text("Reference content.")

    loader = RuntimeSkillLoader()
    loader.load_skill_roots([("shared", Path(tmp))])
    return loader


class SkillToolsLoggingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.loader = _build_loader_with_stub_skill()

    def test_load_skill_body_logs_agent_name(self) -> None:
        tool = create_load_skill_body_tool(self.loader, agent_name="proposal")
        with self.assertLogs("app.common.tools.skill_tools", level="INFO") as cm:
            tool.invoke({"skill_name": "stub_skill"})
        agent_names = [getattr(r, "agent_name", None) for r in cm.records]
        self.assertIn("proposal", agent_names)

    def test_load_skill_reference_logs_agent_name(self) -> None:
        tool = create_load_skill_reference_tool(self.loader, agent_name="supervisor")
        with self.assertLogs("app.common.tools.skill_tools", level="INFO") as cm:
            tool.invoke({"skill_name": "stub_skill", "reference_name": "ref.md"})
        agent_names = [getattr(r, "agent_name", None) for r in cm.records]
        self.assertIn("supervisor", agent_names)

    def test_load_skill_body_default_agent_name_is_empty(self) -> None:
        tool = create_load_skill_body_tool(self.loader)
        with self.assertLogs("app.common.tools.skill_tools", level="INFO") as cm:
            tool.invoke({"skill_name": "stub_skill"})
        agent_names = [getattr(r, "agent_name", None) for r in cm.records]
        self.assertIn("", agent_names)


if __name__ == "__main__":
    unittest.main()
