from __future__ import annotations

"""Tests for agent-agnostic tool factories in app/common/tools package."""

import json
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
APP_ROOT = REPO_ROOT / "app"

from app.core.skill_loader import RuntimeSkillLoader  # noqa: E402
from app.supervisor.dispatch_contract import NoopDispatchBackend  # noqa: E402
from app.common.tools import (  # noqa: E402
    create_load_skill_body_tool,
    create_load_skill_reference_tool,
    create_python_sandbox_tool,
)
from app.supervisor.tools.dispatch_tools import (  # noqa: E402
    create_dispatch_to_specialist_tool,
)


def _make_loader() -> RuntimeSkillLoader:
    loader = RuntimeSkillLoader()
    loader.load_skill_roots(
        [
            ("supervisor_local", APP_ROOT / "supervisor" / "skills"),
            ("shared", APP_ROOT / "common" / "skills"),
        ]
    )
    return loader


class CommonToolsImportTests(unittest.TestCase):
    """Verify all tool factories are importable from app.common.tools."""

    def test_create_load_skill_body_tool_is_importable(self) -> None:
        self.assertTrue(callable(create_load_skill_body_tool))

    def test_create_load_skill_reference_tool_is_importable(self) -> None:
        self.assertTrue(callable(create_load_skill_reference_tool))

    def test_create_dispatch_to_specialist_tool_is_importable(self) -> None:
        self.assertTrue(callable(create_dispatch_to_specialist_tool))

    def test_create_python_sandbox_tool_is_importable(self) -> None:
        self.assertTrue(callable(create_python_sandbox_tool))


class CommonToolsFunctionalTests(unittest.IsolatedAsyncioTestCase):
    """Verify the tool factories work correctly when imported from app.common.tools."""

    def setUp(self) -> None:
        self.loader = _make_loader()
        self.dispatch = NoopDispatchBackend()

    async def test_load_skill_body_returns_markdown(self) -> None:
        tool = create_load_skill_body_tool(self.loader)
        result = await tool.ainvoke({"skill_name": "business-cases"})

        self.assertIn("Treasury", result)

    async def test_load_skill_body_unknown_skill_returns_error(self) -> None:
        tool = create_load_skill_body_tool(self.loader)
        result = await tool.ainvoke({"skill_name": "nonexistent"})

        self.assertIn("nonexistent", result)
        self.assertIn("found", result)

    async def test_load_skill_reference_returns_content(self) -> None:
        tool = create_load_skill_reference_tool(self.loader)
        result = await tool.ainvoke(
            {"skill_name": "python-sandbox", "reference_name": "python_sandbox.md"}
        )

        self.assertGreater(len(result), 0)
        self.assertNotIn("not found", result.lower())

    async def test_dispatch_to_specialist_captures_context_id(self) -> None:
        tool = create_dispatch_to_specialist_tool(
            self.dispatch, lambda: "ctx-dispatch-test"
        )
        result = await tool.ainvoke(
            {
                "target_agent_name": "proposal",
                "normalized_user_request": "Capture FX deal",
            }
        )

        data = json.loads(result)
        self.assertEqual("ctx-dispatch-test", data["dispatch_plan"]["context_id"])


if __name__ == "__main__":
    unittest.main()
