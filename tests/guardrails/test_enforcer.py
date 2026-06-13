from __future__ import annotations

import pathlib

import pytest
import yaml


from app.guardrails.types import (
    Enforcement,
    GuardrailConfig,
    GuardrailError,
    IntentGuardrails,
    PromptRules,
    SharedPromptRules,
)
from app.guardrails.enforcer import Enforcer

_GUARDRAILS_DIR = (
    pathlib.Path(__file__).resolve().parent.parent.parent / "app" / "guardrails"
)


def _make_enforcer(**enforcement_kwargs: object) -> Enforcer:
    enforcement = Enforcement.model_validate(enforcement_kwargs)
    config = GuardrailConfig(enforcement=enforcement)
    return Enforcer(config)


class TestEnforcerFromYaml:
    def test_loads_config_from_yaml(self, tmp_path: pathlib.Path) -> None:
        p = _GUARDRAILS_DIR / "_test_config_loads.yaml"
        data = {
            "version": "1.0",
            "enforcement": {
                "supported_cases": ["amount_increase"],
            },
        }
        p.write_text(yaml.dump(data))
        try:
            enforcer = Enforcer.from_yaml(p)
            assert "amount_increase" in enforcer.config.enforcement.supported_cases
        finally:
            p.unlink(missing_ok=True)

    def test_missing_file_returns_defaults(self, tmp_path: pathlib.Path) -> None:
        p = _GUARDRAILS_DIR / "_test_nonexistent.yaml"
        enforcer = Enforcer.from_yaml(p)
        assert enforcer.config == GuardrailConfig()

    def test_validates_structure(self, tmp_path: pathlib.Path) -> None:
        from pydantic import ValidationError

        p = _GUARDRAILS_DIR / "_test_bad.yaml"
        p.write_text(yaml.dump({"version": "1.0", "bad_field": True}))
        try:
            with pytest.raises(ValidationError):
                Enforcer.from_yaml(p)
        finally:
            p.unlink(missing_ok=True)

    def test_real_config_has_both_hitl_triggers(self) -> None:
        enforcer = Enforcer.from_yaml()
        triggers = {
            t.trigger
            for t in enforcer.config.prompt_rules.shared.required_confirmations
        }
        assert "missing_parameters" in triggers
        assert "irreversible_change" in triggers

    def test_loads_intents_from_yaml(self, tmp_path: pathlib.Path) -> None:
        p = _GUARDRAILS_DIR / "_test_config_intents.yaml"
        data = {
            "version": "1.0",
            "enforcement": {
                "intents": {
                    "blocked": ["DELETE", "MODIFY_MASTER_DATA"],
                    "require_confirmation": ["UPDATE", "CREATE"],
                },
            },
        }
        p.write_text(yaml.dump(data))
        try:
            enforcer = Enforcer.from_yaml(p)
            assert enforcer.config.enforcement.intents.blocked == (
                "DELETE",
                "MODIFY_MASTER_DATA",
            )
            assert enforcer.config.enforcement.intents.require_confirmation == (
                "UPDATE",
                "CREATE",
            )
        finally:
            p.unlink(missing_ok=True)


class TestCheckCase:
    def test_raises_on_unsupported(self) -> None:
        enforcer = _make_enforcer(supported_cases=["amount_increase"])
        with pytest.raises(GuardrailError) as exc_info:
            enforcer.check_case("unknown_case")
        assert exc_info.value.violation.rule == "unsupported_case"

    def test_passes_on_supported(self) -> None:
        enforcer = _make_enforcer(supported_cases=["amount_increase"])
        enforcer.check_case("amount_increase")

    def test_empty_supported_allows_all(self) -> None:
        enforcer = _make_enforcer(supported_cases=[])
        enforcer.check_case("any_case")


class TestCheckCompanyCode:
    @pytest.mark.parametrize(
        "code,allowed,should_raise",
        [
            ("1000", frozenset({"1000", "2000"}), False),
            ("3000", frozenset({"1000", "2000"}), True),
            ("1000", frozenset(), False),
        ],
    )
    def test_check_company_code(
        self, code: str, allowed: frozenset[str], should_raise: bool
    ) -> None:
        enforcer = _make_enforcer(allowed_company_codes=list(allowed))
        if should_raise:
            with pytest.raises(GuardrailError) as exc_info:
                enforcer.check_company_code(code)
            assert exc_info.value.violation.rule == "company_code_not_allowed"
        else:
            enforcer.check_company_code(code)


class TestCheckSandboxCode:
    def test_raises_on_denied_pattern(self) -> None:
        enforcer = _make_enforcer(sandbox_denylist=["import os", "open("])
        with pytest.raises(GuardrailError) as exc_info:
            enforcer.check_sandbox_code("import os\nprint('hi')")
        assert exc_info.value.violation.rule == "sandbox_denied_pattern"

    def test_passes_clean_code(self) -> None:
        enforcer = _make_enforcer(sandbox_denylist=["import os"])
        enforcer.check_sandbox_code("x = 1 + 2\nprint(x)")


_NETWORK_IO_MODULES: tuple[str, ...] = (
    "socket",
    "urllib",
    "http",
    "requests",
    "httpx",
    "ssl",
    "select",
)


class TestProductionSandboxDenylistNetworkIO:
    """Stage 8 — defence-in-depth: production yaml `sandbox_denylist`
    must list both ``import <mod>`` and ``from <mod>`` for every
    network/IO-capable module the LLM could reach. The module
    whitelist (``_ALLOWED_MODULES`` in python_sandbox_tool.py) already
    blocks these; the denylist is the second wall — a future relaxation
    of the whitelist must not silently expose network access.
    """

    @pytest.fixture(scope="class")
    def production_denylist(self) -> tuple[str, ...]:
        enforcer = Enforcer.from_yaml()
        return enforcer.config.enforcement.sandbox_denylist

    @pytest.mark.parametrize("module", _NETWORK_IO_MODULES)
    def test_import_form_present(
        self, module: str, production_denylist: tuple[str, ...]
    ) -> None:
        assert f"import {module}" in production_denylist, (
            f"Production sandbox_denylist missing 'import {module}'"
        )

    @pytest.mark.parametrize("module", _NETWORK_IO_MODULES)
    def test_from_form_present(
        self, module: str, production_denylist: tuple[str, ...]
    ) -> None:
        assert f"from {module}" in production_denylist, (
            f"Production sandbox_denylist missing 'from {module}'"
        )


class TestCheckSandboxCodeNetworkIO:
    """Stage 8 — Enforcer.check_sandbox_code, loaded from the production
    yaml, must raise GuardrailError on every network/IO-capable module
    in both ``import <mod>`` and ``from <mod>`` forms.
    """

    @pytest.fixture(scope="class")
    def production_enforcer(self) -> Enforcer:
        return Enforcer.from_yaml()

    @pytest.mark.parametrize("module", _NETWORK_IO_MODULES)
    def test_blocks_import_form(
        self, module: str, production_enforcer: Enforcer
    ) -> None:
        code = f"import {module}\nx = 1"
        with pytest.raises(GuardrailError) as exc_info:
            production_enforcer.check_sandbox_code(code)
        assert exc_info.value.violation.rule == "sandbox_denied_pattern"
        assert exc_info.value.violation.context.get("pattern") == f"import {module}"

    @pytest.mark.parametrize("module", _NETWORK_IO_MODULES)
    def test_blocks_from_form(self, module: str, production_enforcer: Enforcer) -> None:
        code = f"from {module} import something\nx = 1"
        with pytest.raises(GuardrailError) as exc_info:
            production_enforcer.check_sandbox_code(code)
        assert exc_info.value.violation.rule == "sandbox_denied_pattern"
        assert exc_info.value.violation.context.get("pattern") == f"from {module}"


class TestDisabledToolsFor:
    def test_supervisor_includes_common_and_supervisor(self) -> None:
        enforcer = _make_enforcer(
            disabled_tools={
                "common": ["run_python_sandbox"],
                "supervisor": ["update_case_context"],
                "proposal": [],
                "changer": [],
            }
        )
        result = enforcer.disabled_tools_for("supervisor")
        assert result == {"run_python_sandbox", "update_case_context"}

    def test_proposal_includes_common_only(self) -> None:
        enforcer = _make_enforcer(
            disabled_tools={
                "common": ["run_python_sandbox"],
                "supervisor": ["update_case_context"],
                "proposal": [],
                "changer": [],
            }
        )
        result = enforcer.disabled_tools_for("proposal")
        assert result == {"run_python_sandbox"}


class TestDisabledSkillsFor:
    def test_common_merged_with_agent(self) -> None:
        enforcer = _make_enforcer(
            disabled_skills={
                "common": ["python-sandbox"],
                "supervisor": ["extra-skill"],
                "proposal": [],
                "changer": [],
            }
        )
        result = enforcer.disabled_skills_for("supervisor")
        assert result == {"python-sandbox", "extra-skill"}


class TestGetPromptRulesFor:
    def _make_prompt_enforcer(self) -> Enforcer:
        config = GuardrailConfig(
            prompt_rules=PromptRules(
                shared=SharedPromptRules(
                    forbidden_actions=("Never guess values",),
                    parameter_rules=("Dates in YYYY-MM-DD",),
                ),
                supervisor=("Ask end user for clarification",),
                proposal=("Sort by rate ascending",),
                changer=("Confirm before change",),
            )
        )
        return Enforcer(config)

    def test_supervisor_includes_shared_and_supervisor_rules(self) -> None:
        result = self._make_prompt_enforcer().get_prompt_rules_for("supervisor")
        assert "Never guess values" in result
        assert "Ask end user for clarification" in result
        assert "Sort by rate ascending" not in result

    def test_proposal_includes_shared_and_proposal_rules(self) -> None:
        result = self._make_prompt_enforcer().get_prompt_rules_for("proposal")
        assert "Never guess values" in result
        assert "Sort by rate ascending" in result
        assert "Ask end user for clarification" not in result

    def test_changer_includes_shared_and_changer_rules(self) -> None:
        result = self._make_prompt_enforcer().get_prompt_rules_for("changer")
        assert "Never guess values" in result
        assert "Confirm before change" in result

    def test_format_includes_xml_tags(self) -> None:
        result = self._make_prompt_enforcer().get_prompt_rules_for("supervisor")
        assert "<forbidden_actions>" in result
        assert "</forbidden_actions>" in result
        assert "<supervisor_rules>" in result
        assert "</supervisor_rules>" in result

    def test_confirmation_threshold_substituted(self) -> None:
        from app.guardrails.types import ConfirmationTrigger

        config = GuardrailConfig(
            prompt_rules=PromptRules(
                shared=SharedPromptRules(
                    required_confirmations=(
                        ConfirmationTrigger(
                            trigger="large",
                            message="Over {threshold} needs confirm",
                            threshold=10000.0,
                        ),
                    ),
                ),
            )
        )
        result = Enforcer(config).get_prompt_rules_for("supervisor")
        assert "Over 10000.0 needs confirm" in result
        assert "{threshold}" not in result

    def test_both_hitl_triggers_rendered_in_required_confirmations(self) -> None:
        from app.guardrails.types import ConfirmationTrigger

        config = GuardrailConfig(
            prompt_rules=PromptRules(
                shared=SharedPromptRules(
                    required_confirmations=(
                        ConfirmationTrigger(
                            trigger="missing_parameters",
                            message="set status to 'awaiting_input' and ask the user",
                        ),
                        ConfirmationTrigger(
                            trigger="irreversible_change",
                            message="set status to 'await_confirm' for explicit user approval",
                        ),
                    ),
                ),
            )
        )
        for agent in ("supervisor", "changer", "proposal"):
            result = Enforcer(config).get_prompt_rules_for(agent)  # type: ignore[arg-type]
            assert "<required_confirmations>" in result
            assert "[missing_parameters]" in result
            assert "awaiting_input" in result
            assert "[irreversible_change]" in result
            assert "await_confirm" in result

    def _make_intent_enforcer(
        self,
        blocked: tuple[str, ...] = (),
        require_confirmation: tuple[str, ...] = (),
    ) -> Enforcer:
        config = GuardrailConfig(
            enforcement=Enforcement(
                intents=IntentGuardrails(
                    blocked=blocked,
                    require_confirmation=require_confirmation,
                )
            )
        )
        return Enforcer(config)

    def test_supervisor_includes_blocked_intents(self) -> None:
        enforcer = self._make_intent_enforcer(
            blocked=("DELETE", "ADMIN_ACCESS"),
        )
        result = enforcer.get_prompt_rules_for("supervisor")
        assert "<blocked_intents>" in result
        assert "</blocked_intents>" in result
        assert "DELETE" in result
        assert "ADMIN_ACCESS" in result

    def test_changer_includes_confirmation_intents(self) -> None:
        enforcer = self._make_intent_enforcer(
            require_confirmation=("UPDATE", "CREATE"),
        )
        result = enforcer.get_prompt_rules_for("changer")
        assert "<confirmation_required_intents>" in result
        assert "</confirmation_required_intents>" in result
        assert "UPDATE" in result
        assert "CREATE" in result

    def test_supervisor_excludes_confirmation_intents(self) -> None:
        enforcer = self._make_intent_enforcer(
            blocked=("DELETE",),
            require_confirmation=("UPDATE",),
        )
        result = enforcer.get_prompt_rules_for("supervisor")
        assert "<confirmation_required_intents>" not in result

    def test_changer_excludes_blocked_intents(self) -> None:
        enforcer = self._make_intent_enforcer(
            blocked=("DELETE",),
            require_confirmation=("UPDATE",),
        )
        result = enforcer.get_prompt_rules_for("changer")
        assert "<blocked_intents>" not in result

    def test_proposal_excludes_all_intent_rules(self) -> None:
        enforcer = self._make_intent_enforcer(
            blocked=("DELETE",),
            require_confirmation=("UPDATE",),
        )
        result = enforcer.get_prompt_rules_for("proposal")
        assert "<blocked_intents>" not in result
        assert "<confirmation_required_intents>" not in result

    def test_empty_intents_adds_no_sections(self) -> None:
        enforcer = self._make_intent_enforcer()
        for agent in ("supervisor", "changer", "proposal"):
            result = enforcer.get_prompt_rules_for(agent)  # type: ignore[arg-type]
            assert "<blocked_intents>" not in result
            assert "<confirmation_required_intents>" not in result


class TestGetSupportedCasesGuidance:
    def test_returns_formatted_guidance_for_supported_case_with_description(
        self,
    ) -> None:
        enforcer = _make_enforcer(
            supported_cases=["amount_increase"],
            case_descriptions={
                "amount_increase": "Increase nominal amount on existing instrument",
            },
        )
        result = enforcer.get_supported_cases_guidance()
        assert "amount_increase" in result
        assert "Increase nominal amount on existing instrument" in result

    def test_falls_back_to_titlecased_name_when_no_description(self) -> None:
        enforcer = _make_enforcer(supported_cases=["amount_increase"])
        result = enforcer.get_supported_cases_guidance()
        assert "amount_increase" in result
        assert "Amount Increase" in result

    def test_returns_empty_string_when_no_supported_cases(self) -> None:
        enforcer = _make_enforcer(supported_cases=[])
        assert enforcer.get_supported_cases_guidance() == ""

    def test_sorts_cases_alphabetically(self) -> None:
        enforcer = _make_enforcer(
            supported_cases=["premature", "amount_increase"],
            case_descriptions={
                "amount_increase": "Increase amount",
                "premature": "Premature termination",
            },
        )
        result = enforcer.get_supported_cases_guidance()
        ai_pos = result.index("amount_increase")
        pr_pos = result.index("premature")
        assert ai_pos < pr_pos

    def test_only_includes_supported_cases_not_all_descriptions(self) -> None:
        enforcer = _make_enforcer(
            supported_cases=["amount_increase"],
            case_descriptions={
                "amount_increase": "Increase amount",
                "premature": "Premature termination",
            },
        )
        result = enforcer.get_supported_cases_guidance()
        assert "amount_increase" in result
        assert "premature" not in result
