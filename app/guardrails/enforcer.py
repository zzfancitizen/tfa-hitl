from __future__ import annotations

import logging
from pathlib import Path
from typing import Literal

import yaml

from app.guardrails.types import (
    GuardrailConfig,
    GuardrailError,
    GuardrailViolation,
)

logger = logging.getLogger(__name__)

AgentLayer = Literal["supervisor", "proposal", "changer"]


_AGENT_FIELD_MAP: dict[str, str] = {
    "supervisor": "supervisor",
    "proposal": "proposal",
    "changer": "changer",
}  # UPDATE: add new agent names here when adding agents


class Enforcer:
    """Reads config.yaml once, provides hard enforcement + soft prompt injection."""

    def __init__(self, config: GuardrailConfig) -> None:
        self._config = config

    @classmethod
    def from_yaml(cls, path: Path | None = None) -> Enforcer:
        explicit_path = path is not None
        if path is None:
            path = Path(__file__).resolve().parent / "config.yaml"
        if explicit_path:
            package_dir = Path(__file__).resolve().parent
            if not path.resolve().is_relative_to(package_dir):
                raise ValueError(
                    "Guardrail config must be within the guardrails package directory"
                )
        if not path.exists():
            logger.info(
                "guardrail.config_loaded",
                extra={"source": str(path), "status": "default"},
            )
            return cls(GuardrailConfig())
        with open(path, encoding="utf-8") as f:
            raw = yaml.safe_load(f)
        config = GuardrailConfig.model_validate(raw)
        logger.info(
            "guardrail.config_loaded",
            extra={
                "source": str(path),
                "status": "loaded",
                "supported_cases": sorted(config.enforcement.supported_cases),
            },
        )
        return cls(config)

    @property
    def config(self) -> GuardrailConfig:
        return self._config

    def check_case(self, case: str) -> None:
        supported = self._config.enforcement.supported_cases
        if supported and case not in supported:
            logger.warning(
                "guardrail.blocked",
                extra={
                    "check": "case",
                    "value": case,
                    "result": "blocked",
                    "supported": sorted(supported),
                },
            )
            raise GuardrailError(
                GuardrailViolation(
                    rule="unsupported_case",
                    action=case,
                    context={"supported": ",".join(sorted(supported))},
                    severity="block",
                )
            )

    def check_company_code(self, company_code: str) -> None:
        allowed = self._config.enforcement.allowed_company_codes
        if not allowed:
            return
        if company_code not in allowed:
            logger.warning(
                "guardrail.blocked",
                extra={
                    "check": "company_code",
                    "value": company_code,
                    "result": "blocked",
                    "allowed": sorted(allowed),
                },
            )
            raise GuardrailError(
                GuardrailViolation(
                    rule="company_code_not_allowed",
                    action="check_company_code",
                    context={
                        "allowed": ",".join(sorted(allowed)),
                        "actual": company_code,
                    },
                    severity="block",
                )
            )

    def check_sandbox_code(self, code: str) -> None:
        for pattern in self._config.enforcement.sandbox_denylist:
            if pattern in code:
                logger.warning(
                    "guardrail.blocked",
                    extra={
                        "check": "sandbox_code",
                        "value": pattern,
                        "result": "blocked",
                    },
                )
                raise GuardrailError(
                    GuardrailViolation(
                        rule="sandbox_denied_pattern",
                        action="check_sandbox_code",
                        context={"pattern": pattern},
                        severity="block",
                    )
                )

    def disabled_tools_for(self, agent: AgentLayer) -> set[str]:
        by_agent = self._config.enforcement.disabled_tools
        common = set(by_agent.common)
        field = _AGENT_FIELD_MAP[agent]
        specific = set(getattr(by_agent, field))
        result = common | specific
        if result:
            logger.info(
                "guardrail.disabled_tools",
                extra={"agent": agent, "disabled": sorted(result)},
            )
        return result

    def disabled_skills_for(self, agent: AgentLayer) -> set[str]:
        by_agent = self._config.enforcement.disabled_skills
        common = set(by_agent.common)
        field = _AGENT_FIELD_MAP[agent]
        specific = set(getattr(by_agent, field))
        result = common | specific
        if result:
            logger.info(
                "guardrail.disabled_skills",
                extra={"agent": agent, "disabled": sorted(result)},
            )
        return result

    def get_supported_cases_guidance(self) -> str:
        supported = self._config.enforcement.supported_cases
        if not supported:
            return ""
        descriptions = self._config.enforcement.case_descriptions
        lines: list[str] = []
        for case in sorted(supported):
            description = descriptions.get(case, case.replace("_", " ").title())
            lines.append(f"- {case}: {description}")
        return "\n".join(lines)

    def get_prompt_rules_for(self, agent: AgentLayer) -> str:
        rules = self._config.prompt_rules
        sections: list[str] = []

        shared = rules.shared
        if shared.forbidden_actions:
            sections.append("<forbidden_actions>")
            for r in shared.forbidden_actions:
                sections.append(f"  - {r}")
            sections.append("</forbidden_actions>")

        if shared.required_confirmations:
            sections.append("<required_confirmations>")
            for c in shared.required_confirmations:
                msg = c.message
                if c.threshold is not None:
                    msg = msg.replace("{threshold}", str(c.threshold))
                sections.append(f"  - [{c.trigger}] {msg}")
            sections.append("</required_confirmations>")

        if shared.parameter_rules:
            sections.append("<parameter_rules>")
            for r in shared.parameter_rules:
                sections.append(f"  - {r}")
            sections.append("</parameter_rules>")

        field = _AGENT_FIELD_MAP[agent]
        agent_rules: tuple[str, ...] = getattr(rules, field, ())
        if agent_rules:
            sections.append(f"<{agent}_rules>")
            for r in agent_rules:
                sections.append(f"  - {r}")
            sections.append(f"</{agent}_rules>")

        sections.extend(self._format_intent_rules_for(agent))

        return "\n".join(sections)

    def _format_intent_rules_for(self, agent: AgentLayer) -> list[str]:
        intents = self._config.enforcement.intents
        sections: list[str] = []

        if agent == "supervisor" and intents.blocked:
            sections.append("<blocked_intents>")
            sections.append(
                "You MUST refuse any user request that maps to the following intents. "
                "Do not dispatch these to any specialist. Respond with a clear explanation "
                "that this operation is not permitted."
            )
            for intent in intents.blocked:
                sections.append(f"  - {intent}")
            sections.append("</blocked_intents>")

        if agent == "changer" and intents.require_confirmation:
            sections.append("<confirmation_required_intents>")
            sections.append(
                "The following operation types require explicit user confirmation "
                "before execution. Always present a summary of the proposed changes "
                'and set status to "await_confirm" before proceeding.'
            )
            for intent in intents.require_confirmation:
                sections.append(f"  - {intent}")
            sections.append("</confirmation_required_intents>")

        return sections
