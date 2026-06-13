from __future__ import annotations

from unittest.mock import MagicMock

import pytest


def _all_agent_classes() -> list[tuple[str, type, dict[str, object]]]:
    """Return (name, class, init_kwargs) for every agent in the system.

    UPDATE: add new agent entries here when adding agents.
    """
    from app.changer.backend import StubChangerBackend
    from app.proposal.backend import StubProposalBackend

    from app.changer.agent import ChangerAgent
    from app.proposal.agent import ProposalAgent
    from app.supervisor.agent import SupervisorAgent

    return [
        (
            "supervisor",
            SupervisorAgent,
            {"llm": MagicMock(), "dispatch_backend": MagicMock()},
        ),
        (
            "proposal",
            ProposalAgent,
            {"llm": MagicMock(), "backend": StubProposalBackend()},
        ),
        (
            "changer",
            ChangerAgent,
            {"llm": MagicMock(), "backend": StubChangerBackend()},
        ),
    ]


class TestAllAgentsHaveEnforcer:
    @pytest.mark.parametrize(
        "name,cls,kwargs",
        _all_agent_classes(),
        ids=lambda x: x if isinstance(x, str) else "",
    )
    def test_enforcer_is_set(
        self, name: str, cls: type, kwargs: dict[str, object]
    ) -> None:
        agent = cls(**kwargs)
        assert hasattr(agent, "_enforcer"), f"{name} agent missing _enforcer attribute"
        assert agent._enforcer is not None, (
            f"{name} agent has _enforcer=None (auto-load failed?)"
        )


class TestAllAgentsHaveGuardrailRulesInPrompt:
    @pytest.mark.parametrize(
        "name,cls,kwargs",
        _all_agent_classes(),
        ids=lambda x: x if isinstance(x, str) else "",
    )
    def test_prompt_contains_guardrail_tags(
        self, name: str, cls: type, kwargs: dict[str, object]
    ) -> None:
        agent = cls(**kwargs)
        assert "<forbidden_actions>" in agent.system_prompt, (
            f"{name} prompt missing guardrail rules"
        )


class TestAllAgentsHavePythonSandbox:
    @pytest.mark.parametrize(
        "name,cls,kwargs",
        _all_agent_classes(),
        ids=lambda x: x if isinstance(x, str) else "",
    )
    def test_python_sandbox_tool_in_tools(
        self, name: str, cls: type, kwargs: dict[str, object]
    ) -> None:
        agent = cls(**kwargs)
        tool_names = [t.name for t in agent.tools]
        assert "run_python_sandbox" in tool_names, (
            f"{name} agent should have run_python_sandbox enabled"
        )

    @pytest.mark.parametrize(
        "name,cls,kwargs",
        _all_agent_classes(),
        ids=lambda x: x if isinstance(x, str) else "",
    )
    def test_python_sandbox_skill_in_skills(
        self, name: str, cls: type, kwargs: dict[str, object]
    ) -> None:
        agent = cls(**kwargs)
        skill_names = [
            d.skill_name for d in agent.skill_loader.list_skill_descriptors()
        ]
        assert "python-sandbox" in skill_names, (
            f"{name} agent should have python-sandbox skill enabled"
        )
