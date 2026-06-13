from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class GuardrailViolation(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    rule: str
    action: str
    context: dict[str, str] = Field(default_factory=dict)
    severity: Literal["block", "warn", "log"]


class GuardrailError(Exception):
    def __init__(self, violation: GuardrailViolation) -> None:
        self.violation = violation
        super().__init__(f"Guardrail violated: {violation.rule}")


class ConfirmationTrigger(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    trigger: str
    message: str
    threshold: float | None = None


class SharedPromptRules(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    forbidden_actions: tuple[str, ...] = ()
    required_confirmations: tuple[ConfirmationTrigger, ...] = ()
    parameter_rules: tuple[str, ...] = ()


class PromptRules(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    shared: SharedPromptRules = Field(default_factory=SharedPromptRules)
    supervisor: tuple[str, ...] = ()
    proposal: tuple[str, ...] = ()
    changer: tuple[str, ...] = ()


class DisabledByAgent(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    supervisor: tuple[str, ...] = ()
    common: tuple[str, ...] = ()
    proposal: tuple[str, ...] = ()
    changer: tuple[str, ...] = ()


class EnforcementLimits(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    max_batch_size: int = 100
    max_llm_calls_per_request: int = 10
    max_odata_calls_per_request: int = 50
    max_tool_retries: int = 2
    graph_recursion_limit: int = 50
    context_ttl_seconds: float = 1200.0
    sandbox_max_code_length: int = 4000
    sandbox_max_stdout_length: int = 50000
    sandbox_timeout_seconds: float = 15.0


class IntentGuardrails(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    blocked: tuple[str, ...] = ()
    require_confirmation: tuple[str, ...] = ()


class Enforcement(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    supported_cases: frozenset[str] = Field(default_factory=frozenset)
    case_descriptions: dict[str, str] = Field(default_factory=dict)
    disabled_tools: DisabledByAgent = Field(default_factory=DisabledByAgent)
    disabled_skills: DisabledByAgent = Field(default_factory=DisabledByAgent)
    limits: EnforcementLimits = Field(default_factory=EnforcementLimits)
    allowed_company_codes: frozenset[str] = Field(default_factory=frozenset)
    sandbox_denylist: tuple[str, ...] = ()
    intents: IntentGuardrails = Field(default_factory=IntentGuardrails)


class GuardrailConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    version: str = "1.0"
    prompt_rules: PromptRules = Field(default_factory=PromptRules)
    enforcement: Enforcement = Field(default_factory=Enforcement)
