from __future__ import annotations

"""Supervisor-specific tool behaviour tests."""

import unittest
from pathlib import Path

from app.core.skill_loader import RuntimeSkillLoader
from app.common.tools import (
    create_load_skill_body_tool,
    create_load_skill_reference_tool,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
APP_ROOT = REPO_ROOT / "app"


def _loader_with_python_sandbox() -> RuntimeSkillLoader:
    loader = RuntimeSkillLoader()
    loader.load_skill_roots(
        [
            ("supervisor_local", APP_ROOT / "supervisor" / "skills"),
            ("shared", APP_ROOT / "common" / "skills"),
        ]
    )
    skill_dir = APP_ROOT / "common" / "skills" / "python-sandbox"
    descriptor = loader._build_descriptor(
        layer="shared",
        skill_dir=skill_dir,
        skill_md_path=skill_dir / "SKILL.md",
    )
    loader._skills[descriptor.skill_name] = descriptor
    return loader


class SupervisorToolsTests(unittest.IsolatedAsyncioTestCase):
    async def test_load_skill_body_does_not_include_reference_contents(self) -> None:
        """Body loader must return body markdown only — no reference file contents."""
        tool = create_load_skill_body_tool(_loader_with_python_sandbox())
        result = await tool.ainvoke({"skill_name": "python-sandbox"})

        self.assertIn("Python snippet", result)
        self.assertNotIn("Output Fields", result)

    async def test_load_skill_reference_unknown_reference_lists_available(self) -> None:
        """Unknown reference name must list available references."""
        tool = create_load_skill_reference_tool(_loader_with_python_sandbox())
        result = await tool.ainvoke(
            {"skill_name": "python-sandbox", "reference_name": "nonexistent.md"}
        )

        self.assertIn("nonexistent.md", result)
        self.assertIn("Available", result)

    async def test_load_skill_reference_unknown_skill_returns_not_found(self) -> None:
        """Unknown skill name must return a clear not-found message."""
        loader = RuntimeSkillLoader()
        loader.load_skill_roots([("shared", APP_ROOT / "common" / "skills")])
        tool = create_load_skill_reference_tool(loader)
        result = await tool.ainvoke(
            {"skill_name": "ghost_skill", "reference_name": "anything.md"}
        )

        self.assertIn("ghost_skill", result)
        self.assertIn("found", result)


if __name__ == "__main__":
    unittest.main()
