from __future__ import annotations

from unittest.mock import MagicMock


def _make_loader(
    *,
    body: str | None = "# Skill body markdown",
    reference_content: str | None = "Reference content",
    reference_names: list[str] | None = None,
) -> MagicMock:
    loader = MagicMock()
    detail = MagicMock()
    detail.body_markdown = body
    loader.get_skill_detail.return_value = detail if body is not None else None
    loader.get_descriptor.return_value = (
        MagicMock() if reference_content is not None else None
    )
    loader.get_reference_content.return_value = reference_content
    loader.get_reference_names.return_value = reference_names or []
    return loader


class TestCreateLoadSkillBodyTool:
    def test_returns_tool_with_correct_name(self) -> None:
        from app.common.tools.skill_tools import create_load_skill_body_tool

        tool = create_load_skill_body_tool(_make_loader())
        assert tool.name == "load_skill_body"

    def test_calling_tool_with_known_skill_returns_body(self) -> None:
        from app.common.tools.skill_tools import create_load_skill_body_tool

        loader = _make_loader(body="## Instructions\nDo this.")
        tool = create_load_skill_body_tool(loader)

        result = tool.invoke({"skill_name": "my_skill"})

        assert result == "## Instructions\nDo this."

    def test_calling_tool_with_unknown_skill_returns_not_found_message(self) -> None:
        from app.common.tools.skill_tools import create_load_skill_body_tool

        loader = _make_loader(body=None)
        tool = create_load_skill_body_tool(loader)

        result = tool.invoke({"skill_name": "ghost_skill"})

        assert "ghost_skill" in result
        assert "No runtime skill" in result

    def test_loader_get_skill_detail_called_with_skill_name(self) -> None:
        from app.common.tools.skill_tools import create_load_skill_body_tool

        loader = _make_loader()
        tool = create_load_skill_body_tool(loader)
        tool.invoke({"skill_name": "target_skill"})

        loader.get_skill_detail.assert_called_once_with("target_skill")


class TestCreateLoadSkillReferenceTool:
    def test_returns_tool_with_correct_name(self) -> None:
        from app.common.tools.skill_tools import create_load_skill_reference_tool

        tool = create_load_skill_reference_tool(_make_loader())
        assert tool.name == "load_skill_reference"

    def test_calling_tool_with_known_reference_returns_content(self) -> None:
        from app.common.tools.skill_tools import create_load_skill_reference_tool

        loader = _make_loader(reference_content="Ref data here.")
        tool = create_load_skill_reference_tool(loader)

        result = tool.invoke({"skill_name": "my_skill", "reference_name": "guide.md"})

        assert result == "Ref data here."

    def test_unknown_skill_returns_not_found_message(self) -> None:
        from app.common.tools.skill_tools import create_load_skill_reference_tool

        loader = _make_loader(reference_content=None)
        loader.get_descriptor.return_value = None
        tool = create_load_skill_reference_tool(loader)

        result = tool.invoke({"skill_name": "ghost", "reference_name": "ref.md"})

        assert "ghost" in result
        assert "No runtime skill" in result

    def test_unknown_reference_lists_available_references(self) -> None:
        from app.common.tools.skill_tools import create_load_skill_reference_tool

        loader = MagicMock()
        loader.get_descriptor.return_value = MagicMock()  # skill exists
        loader.get_reference_content.return_value = None  # but reference is missing
        loader.get_reference_names.return_value = ["a.md", "b.md"]
        tool = create_load_skill_reference_tool(loader)

        result = tool.invoke({"skill_name": "my_skill", "reference_name": "missing.md"})

        assert "missing.md" in result
        assert "a.md" in result
        assert "b.md" in result

    def test_unknown_reference_with_no_available_files_shows_none(self) -> None:
        from app.common.tools.skill_tools import create_load_skill_reference_tool

        loader = MagicMock()
        loader.get_descriptor.return_value = MagicMock()  # skill exists
        loader.get_reference_content.return_value = None  # but reference is missing
        loader.get_reference_names.return_value = []
        tool = create_load_skill_reference_tool(loader)

        result = tool.invoke({"skill_name": "my_skill", "reference_name": "missing.md"})

        assert "(none)" in result
