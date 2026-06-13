from __future__ import annotations

import logging

from langchain_core.tools import BaseTool, tool

from app.core.skill_loader import RuntimeSkillLoader

logger = logging.getLogger(__name__)


def create_load_skill_body_tool(
    skill_loader: RuntimeSkillLoader, *, agent_name: str = ""
) -> BaseTool:
    @tool
    def load_skill_body(skill_name: str) -> str:
        """Load the full instruction body of a runtime skill on demand.

        Call this when the user's intent matches a skill and you need its
        step-by-step execution guide. Returns body markdown only; reference
        files must be loaded separately with load_skill_reference.
        """
        logger.info(
            "tool.called",
            extra={
                "agent_name": agent_name,
                "used_tool": "load_skill_body",
                "used_skill": skill_name,
                "tool_input": skill_name,
            },
        )
        detail = skill_loader.get_skill_detail(skill_name)
        if detail is None:
            result = f"No runtime skill named '{skill_name}' found."
        else:
            result = detail.body_markdown
        logger.info(
            "tool.result",
            extra={
                "agent_name": agent_name,
                "used_tool": "load_skill_body",
                "tool_output": result[:500],
                "success": detail is not None,
            },
        )
        return result

    return load_skill_body


def create_load_skill_reference_tool(
    skill_loader: RuntimeSkillLoader, *, agent_name: str = ""
) -> BaseTool:
    @tool
    def load_skill_reference(skill_name: str, reference_name: str) -> str:
        """Load a single reference document for a runtime skill on demand.

        Call this when the skill body instructs you to consult a specific
        reference file. Pass the exact filename (e.g. 'dispatch_targets.md').
        """
        logger.info(
            "tool.called",
            extra={
                "agent_name": agent_name,
                "used_tool": "load_skill_reference",
                "used_skill": skill_name,
                "tool_input": f"{skill_name}/{reference_name}",
            },
        )
        descriptor = skill_loader.get_descriptor(skill_name)
        if descriptor is None:
            result = f"No runtime skill named '{skill_name}' found."
            logger.info(
                "tool.result",
                extra={
                    "agent_name": agent_name,
                    "used_tool": "load_skill_reference",
                    "tool_output": result,
                    "success": False,
                },
            )
            return result

        content = skill_loader.get_reference_content(skill_name, reference_name)
        if content is None:
            available = skill_loader.get_reference_names(skill_name)
            available_list = ", ".join(available) if available else "(none)"
            result = (
                f"Reference '{reference_name}' not found. Available: {available_list}"
            )
            logger.info(
                "tool.result",
                extra={
                    "agent_name": agent_name,
                    "used_tool": "load_skill_reference",
                    "tool_output": result,
                    "success": False,
                },
            )
            return result
        logger.info(
            "tool.result",
            extra={
                "agent_name": agent_name,
                "used_tool": "load_skill_reference",
                "tool_output": content[:500],
                "success": True,
            },
        )
        return content

    return load_skill_reference
