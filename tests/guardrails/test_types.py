from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.guardrails.types import (
    ConfirmationTrigger,
    DisabledByAgent,
    Enforcement,
    EnforcementLimits,
    GuardrailConfig,
    GuardrailError,
    GuardrailViolation,
    IntentGuardrails,
    PromptRules,
    SharedPromptRules,
)


class TestGuardrailViolation:
    def test_is_frozen(self) -> None:
        v = GuardrailViolation(rule="r", action="a", severity="block")
        with pytest.raises(ValidationError):
            v.rule = "changed"  # type: ignore[misc]

    def test_forbids_extra_fields(self) -> None:
        with pytest.raises(ValidationError):
            GuardrailViolation(rule="r", action="a", severity="block", extra="bad")  # type: ignore[call-arg]

    def test_severity_must_be_literal(self) -> None:
        with pytest.raises(ValidationError):
            GuardrailViolation(rule="r", action="a", severity="invalid")  # type: ignore[arg-type]

    def test_context_defaults_to_empty_dict(self) -> None:
        v = GuardrailViolation(rule="r", action="a", severity="warn")
        assert v.context == {}


class TestGuardrailError:
    def test_carries_violation(self) -> None:
        violation = GuardrailViolation(
            rule="blocked_intent", action="DELETE", severity="block"
        )
        err = GuardrailError(violation)
        assert err.violation is violation
        assert "blocked_intent" in str(err)


class TestConfirmationTrigger:
    def test_is_frozen(self) -> None:
        ct = ConfirmationTrigger(trigger="t", message="m")
        with pytest.raises(ValidationError):
            ct.trigger = "x"  # type: ignore[misc]

    def test_threshold_defaults_to_none(self) -> None:
        ct = ConfirmationTrigger(trigger="t", message="m")
        assert ct.threshold is None

    def test_threshold_can_be_set(self) -> None:
        ct = ConfirmationTrigger(trigger="t", message="m", threshold=10000.0)
        assert ct.threshold == 10000.0


class TestSharedPromptRules:
    def test_defaults_to_empty_tuples(self) -> None:
        s = SharedPromptRules()
        assert s.forbidden_actions == ()
        assert s.required_confirmations == ()
        assert s.parameter_rules == ()


class TestPromptRules:
    def test_defaults_to_empty(self) -> None:
        p = PromptRules()
        assert p.supervisor == ()
        assert p.proposal == ()
        assert p.changer == ()
        assert isinstance(p.shared, SharedPromptRules)


class TestDisabledByAgent:
    def test_defaults_to_empty(self) -> None:
        d = DisabledByAgent()
        assert d.supervisor == ()
        assert d.common == ()
        assert d.proposal == ()
        assert d.changer == ()


class TestEnforcementLimits:
    def test_has_correct_defaults(self) -> None:
        lim = EnforcementLimits()
        assert lim.max_batch_size == 100
        assert lim.max_llm_calls_per_request == 10
        assert lim.max_odata_calls_per_request == 50
        assert lim.max_tool_retries == 2
        assert lim.graph_recursion_limit == 50
        assert lim.context_ttl_seconds == 1200.0
        assert lim.sandbox_max_code_length == 4000
        assert lim.sandbox_max_stdout_length == 50000
        assert lim.sandbox_timeout_seconds == 15.0


class TestIntentGuardrails:
    def test_defaults_to_empty_tuples(self) -> None:
        ig = IntentGuardrails()
        assert ig.blocked == ()
        assert ig.require_confirmation == ()

    def test_is_frozen(self) -> None:
        ig = IntentGuardrails(blocked=("DELETE",))
        with pytest.raises(ValidationError):
            ig.blocked = ("CHANGED",)  # type: ignore[misc]

    def test_forbids_extra_fields(self) -> None:
        with pytest.raises(ValidationError):
            IntentGuardrails(blocked=("DELETE",), extra="bad")  # type: ignore[call-arg]

    def test_accepts_valid_values(self) -> None:
        ig = IntentGuardrails(
            blocked=("DELETE", "ADMIN_ACCESS"),
            require_confirmation=("UPDATE", "CREATE"),
        )
        assert ig.blocked == ("DELETE", "ADMIN_ACCESS")
        assert ig.require_confirmation == ("UPDATE", "CREATE")


class TestEnforcement:
    def test_defaults_to_empty(self) -> None:
        e = Enforcement()
        assert e.supported_cases == frozenset()
        assert e.allowed_company_codes == frozenset()
        assert e.sandbox_denylist == ()

    def test_case_descriptions_defaults_to_empty_dict(self) -> None:
        e = Enforcement()
        assert e.case_descriptions == {}

    def test_case_descriptions_accepts_mapping(self) -> None:
        e = Enforcement(
            case_descriptions={"amount_increase": "Increase nominal amount"}
        )
        assert e.case_descriptions == {"amount_increase": "Increase nominal amount"}

    def test_intents_defaults_to_empty(self) -> None:
        e = Enforcement()
        assert e.intents.blocked == ()
        assert e.intents.require_confirmation == ()

    def test_intents_accepts_config(self) -> None:
        e = Enforcement(
            intents={"blocked": ["DELETE"], "require_confirmation": ["UPDATE"]}
        )
        assert e.intents.blocked == ("DELETE",)
        assert e.intents.require_confirmation == ("UPDATE",)


class TestGuardrailConfig:
    def test_is_frozen(self) -> None:
        cfg = GuardrailConfig()
        with pytest.raises(ValidationError):
            cfg.version = "2.0"  # type: ignore[misc]

    def test_forbids_extra_fields(self) -> None:
        with pytest.raises(ValidationError):
            GuardrailConfig(extra_field="bad")  # type: ignore[call-arg]

    def test_empty_config_has_safe_defaults(self) -> None:
        cfg = GuardrailConfig()
        assert cfg.version == "1.0"
        assert cfg.enforcement.limits.max_tool_retries == 2
        assert cfg.prompt_rules.shared.forbidden_actions == ()

    def test_round_trips_from_dict(self) -> None:
        raw = {
            "version": "1.0",
            "enforcement": {
                "supported_cases": ["amount_increase"],
                "case_descriptions": {
                    "amount_increase": "Increase nominal amount on existing instrument",
                },
                "limits": {"max_tool_retries": 3},
            },
        }
        cfg = GuardrailConfig.model_validate(raw)
        assert "amount_increase" in cfg.enforcement.supported_cases
        assert cfg.enforcement.limits.max_tool_retries == 3
        assert (
            cfg.enforcement.case_descriptions["amount_increase"]
            == "Increase nominal amount on existing instrument"
        )

    def test_round_trips_with_intents(self) -> None:
        raw = {
            "version": "1.0",
            "enforcement": {
                "supported_cases": ["amount_increase"],
                "intents": {
                    "blocked": ["DELETE", "MODIFY_MASTER_DATA"],
                    "require_confirmation": ["UPDATE", "CREATE"],
                },
            },
        }
        cfg = GuardrailConfig.model_validate(raw)
        assert cfg.enforcement.intents.blocked == ("DELETE", "MODIFY_MASTER_DATA")
        assert cfg.enforcement.intents.require_confirmation == ("UPDATE", "CREATE")
