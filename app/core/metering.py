from __future__ import annotations

import logging
import os
import threading
from contextvars import ContextVar
from enum import Enum
from typing import Callable

from opentelemetry import metrics
from pydantic import BaseModel, ConfigDict

logger = logging.getLogger(__name__)

_METER_NAME = "cloud_sdk_metering"

_OPS_COUNTER_NAME = "sap.metering.gen_ai.operations_count"
_INPUT_TOKENS_COUNTER_NAME = "sap.metering.gen_ai.total_input_tokens_count"
_OUTPUT_TOKENS_COUNTER_NAME = "sap.metering.gen_ai.total_output_tokens_count"

_TENANT_UNKNOWN = "unknown"
_ORIGIN_UNKNOWN = "unknown"

_ops_counter: object | None = None
_input_counter: object | None = None
_output_counter: object | None = None

_env_warning_emitted: bool = False


class StepType(str, Enum):
    INTENT_CLASSIFICATION = "intent_classification"
    PLAN_GENERATION = "plan_generation"
    TOOL_CALL = "tool_call"
    INTERNAL_LLM_CALL = "internal_llm_call"
    FORMAT_RESPONSE = "format_response"
    DETERMINISTIC_API_CALL = "deterministic_api_call"
    RETRY_ATTEMPT = "retry_attempt"
    TECHNICAL_ERROR = "technical_error"
    LOGGING_AUDIT = "logging_audit"
    MEMORY_RETRIEVAL = "memory_retrieval"


# UPDATE: register high-cost tools here per Golden Path Agent Action Cost Reference.
# Default cost is 1. Adding entries requires written justification (document
# grounding → chunks_consulted, multi-modal → modality count, etc.).
# Do not inflate Action counts to increase revenue.
STEP_COSTS_BY_TOOL: dict[str, int | Callable[[object], int]] = {}


class StepRecord(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    step_number: int
    step_type: StepType
    tool_name: str | None = None
    description: str | None = None
    iteration_count: int = 1
    cost: int = 1


class ZeroStepRecord(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    step_type: StepType
    tool_name: str | None = None
    description: str | None = None
    attempt: int | None = None
    reason: str | None = None


def _resolve_tool_cost(tool_name: str, result: object | None = None) -> int:
    entry = STEP_COSTS_BY_TOOL.get(tool_name)
    if entry is None:
        return 1
    if callable(entry):
        try:
            return int(entry(result))
        except Exception:
            return 1
    return int(entry)


class StepCounter:
    """Tracks per-request step records.

    Lives on a process-global accumulator (mirroring `_GlobalUsageAccumulator`
    in app.core.token_usage) so sub-agents dispatched via asyncio.create_task
    or thread pools propagate their steps back to the parent's request total.
    """

    # UPDATE: when adding a new agent, hook record_internal_llm_call() ONLY
    # for genuine in-tool LLM helpers (translation, content generators called
    # from inside a tool body). Do NOT hook it for parent→sub-agent dispatch
    # — sub-agents share this process-global StepCounter accumulator (see
    # class docstring), so a parent-side hook would double-count.
    # When adding a new tool node wrapper, hook record_tool_call /
    # record_retry_attempt / record_technical_error (see ResilientToolNode).

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._steps: list[StepRecord] = []
        self._zero_step_operations: list[ZeroStepRecord] = []
        self._intent_recorded: bool = False
        self._plan_recorded: bool = False
        self._format_recorded: bool = False

    def _next_step_number(self) -> int:
        return len(self._steps) + 1

    def record_intent_classification(self, description: str | None = None) -> None:
        with self._lock:
            if self._intent_recorded:
                logger.warning("[STEP_COUNTER] Duplicate intent_classification skipped")
                return
            self._intent_recorded = True
            self._steps.append(
                StepRecord(
                    step_number=self._next_step_number(),
                    step_type=StepType.INTENT_CLASSIFICATION,
                    description=description,
                    cost=0,
                )
            )

    def record_plan_generation(self, description: str | None = None) -> None:
        with self._lock:
            if self._plan_recorded:
                logger.warning("[STEP_COUNTER] Duplicate plan_generation skipped")
                return
            self._plan_recorded = True
            self._steps.append(
                StepRecord(
                    step_number=self._next_step_number(),
                    step_type=StepType.PLAN_GENERATION,
                    description=description,
                    cost=1,
                )
            )

    def record_tool_call(
        self,
        tool_name: str,
        description: str | None = None,
        result: object | None = None,
    ) -> None:
        cost = _resolve_tool_cost(tool_name, result)
        with self._lock:
            self._steps.append(
                StepRecord(
                    step_number=self._next_step_number(),
                    step_type=StepType.TOOL_CALL,
                    tool_name=tool_name,
                    description=description,
                    cost=cost,
                )
            )

    def record_internal_llm_call(
        self, tool_name: str, description: str | None = None
    ) -> None:
        with self._lock:
            self._steps.append(
                StepRecord(
                    step_number=self._next_step_number(),
                    step_type=StepType.INTERNAL_LLM_CALL,
                    tool_name=tool_name,
                    description=description,
                    cost=1,
                )
            )

    def record_format_response(self, description: str | None = None) -> None:
        with self._lock:
            if self._format_recorded:
                logger.warning("[STEP_COUNTER] Duplicate format_response skipped")
                return
            self._format_recorded = True
            self._steps.append(
                StepRecord(
                    step_number=self._next_step_number(),
                    step_type=StepType.FORMAT_RESPONSE,
                    description=description,
                    cost=1,
                )
            )

    def record_deterministic_api_call(
        self, tool_name: str, description: str | None = None
    ) -> None:
        with self._lock:
            self._zero_step_operations.append(
                ZeroStepRecord(
                    step_type=StepType.DETERMINISTIC_API_CALL,
                    tool_name=tool_name,
                    description=description,
                )
            )

    def record_retry_attempt(self, tool_name: str, attempt: int, reason: str) -> None:
        with self._lock:
            self._zero_step_operations.append(
                ZeroStepRecord(
                    step_type=StepType.RETRY_ATTEMPT,
                    tool_name=tool_name,
                    attempt=attempt,
                    reason=reason,
                )
            )
            for i in range(len(self._steps) - 1, -1, -1):
                if (
                    self._steps[i].step_type == StepType.TOOL_CALL
                    and self._steps[i].tool_name == tool_name
                ):
                    bumped = self._steps[i].model_copy(
                        update={"iteration_count": self._steps[i].iteration_count + 1}
                    )
                    self._steps[i] = bumped
                    break

    def record_technical_error(self, kind: str, message: str) -> None:
        with self._lock:
            self._zero_step_operations.append(
                ZeroStepRecord(
                    step_type=StepType.TECHNICAL_ERROR,
                    tool_name=kind,
                    reason=message,
                )
            )

    def record_logging_audit(self, description: str | None = None) -> None:
        with self._lock:
            self._zero_step_operations.append(
                ZeroStepRecord(
                    step_type=StepType.LOGGING_AUDIT, description=description
                )
            )

    def record_memory_retrieval(self, description: str | None = None) -> None:
        with self._lock:
            self._zero_step_operations.append(
                ZeroStepRecord(
                    step_type=StepType.MEMORY_RETRIEVAL, description=description
                )
            )

    def get_total_actions(self) -> int:
        with self._lock:
            return sum(s.cost for s in self._steps)

    def get_total_steps(self) -> int:
        with self._lock:
            return len(self._steps)

    def get_step_breakdown(self) -> dict[str, int]:
        with self._lock:
            breakdown: dict[str, int] = {}
            for step in self._steps:
                key = step.step_type.value
                breakdown[key] = breakdown.get(key, 0) + 1
            return breakdown

    def get_zero_step_operations(self) -> list[ZeroStepRecord]:
        with self._lock:
            return list(self._zero_step_operations)

    def get_steps(self) -> list[StepRecord]:
        with self._lock:
            return list(self._steps)


_step_counter_var: ContextVar[StepCounter | None] = ContextVar(
    "step_counter", default=None
)


def get_step_counter() -> StepCounter:
    """Return the current request's StepCounter, lazily creating one.

    Mirrors the ``_metering_context`` ContextVar pattern in this module:
    each A2A request runs in its own ContextVar context, so ``get`` /
    ``set`` calls do NOT leak across concurrent requests on the same
    event loop. ``asyncio.create_task`` copies the parent's ContextVar
    state, so sub-agent dispatches still aggregate into the parent
    request's counter — preserving the original sub-agent-aggregation
    goal without the cross-request leak that motivated this refactor
    (review C1, post-7ac755b).
    """
    counter = _step_counter_var.get()
    if counter is None:
        counter = StepCounter()
        _step_counter_var.set(counter)
    return counter


def reset_step_counter() -> None:
    """Install a fresh StepCounter for the current request context."""
    _step_counter_var.set(StepCounter())


class MeteringContext(BaseModel):
    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    claims: object | None = None
    origin: str = _ORIGIN_UNKNOWN


_metering_context: ContextVar[MeteringContext] = ContextVar(
    "metering_ctx", default=MeteringContext()
)


def set_metering_context(*, claims: object | None, origin: str | None) -> None:
    resolved_origin = origin if origin else _ORIGIN_UNKNOWN
    _metering_context.set(MeteringContext(claims=claims, origin=resolved_origin))


def get_metering_context() -> MeteringContext:
    return _metering_context.get()


def reset_metering_context() -> None:
    _metering_context.set(MeteringContext())


def _system_role() -> str | None:
    return os.environ.get("APPFND_CLD_SYSTEM_ROLE") or None


def _entity_id() -> str | None:
    return os.environ.get("SAP_METERING_ENTITY_ID") or None


def _emit_env_warning_once(missing: list[str]) -> None:
    global _env_warning_emitted
    if _env_warning_emitted:
        return
    _env_warning_emitted = True
    logger.warning(
        "[METERING] %s unset; counters disabled for the lifetime of the process",
        ", ".join(missing),
    )


def _setup_metrics() -> None:
    global _ops_counter, _input_counter, _output_counter
    if (
        _ops_counter is not None
        and _input_counter is not None
        and _output_counter is not None
    ):
        return
    meter = metrics.get_meter_provider().get_meter(_METER_NAME)
    if _ops_counter is None:
        _ops_counter = meter.create_counter(
            name=_OPS_COUNTER_NAME,
            description="Number of agent operations (steps) per request",
        )
    if _input_counter is None:
        _input_counter = meter.create_counter(
            name=_INPUT_TOKENS_COUNTER_NAME,
            description="Total input tokens consumed by LLM calls",
        )
    if _output_counter is None:
        _output_counter = meter.create_counter(
            name=_OUTPUT_TOKENS_COUNTER_NAME,
            description="Total output tokens produced by LLM calls",
        )


def _reset_module_state_for_tests() -> None:
    global _ops_counter, _input_counter, _output_counter, _env_warning_emitted
    _ops_counter = None
    _input_counter = None
    _output_counter = None
    _env_warning_emitted = False
    reset_step_counter()
    reset_metering_context()
    STEP_COSTS_BY_TOOL.clear()


def _get_tenant_id(claims: object | None) -> str:
    if claims is None:
        return _TENANT_UNKNOWN
    sap_gtid = getattr(claims, "sap_gtid", None)
    if isinstance(sap_gtid, str) and sap_gtid:
        return sap_gtid
    return _TENANT_UNKNOWN


def _ops_attrs(
    *, tenant_id: str, origin: str, system_role: str, entity_id: str
) -> dict[str, str]:
    return {
        "sap.tenancy.tenant_id": tenant_id,
        "sap.ai.agent.trigger.type": origin or _ORIGIN_UNKNOWN,
        "sap.cld.system_role": system_role,
        "sap.metering.entity.id": entity_id,
    }


def _token_attrs(
    *,
    tenant_id: str,
    origin: str,
    system_role: str,
    entity_id: str,
    provider: str,
    model: str,
) -> dict[str, str]:
    attrs = _ops_attrs(
        tenant_id=tenant_id,
        origin=origin,
        system_role=system_role,
        entity_id=entity_id,
    )
    attrs["gen_ai.provider.name"] = provider
    attrs["gen_ai.request.model"] = model
    return attrs


def _collect_missing_metering_env() -> list[str]:
    return [
        name
        for name, value in (
            ("APPFND_CLD_SYSTEM_ROLE", _system_role()),
            ("SAP_METERING_ENTITY_ID", _entity_id()),
        )
        if not value
    ]


def _required_env() -> tuple[str, str] | None:
    missing = _collect_missing_metering_env()
    if missing:
        _emit_env_warning_once(missing)
        return None
    system_role = _system_role()
    entity_id = _entity_id()
    assert system_role is not None and entity_id is not None
    return system_role, entity_id


def _enforcement_enabled() -> bool:
    return os.environ.get("METERING_ENFORCE_ENV", "").strip().lower() in (
        "true",
        "1",
        "yes",
    )


def validate_metering_env() -> None:
    """Startup check for metering environment variables.

    Under METERING_ENFORCE_ENV=true (production), missing or empty
    APPFND_CLD_SYSTEM_ROLE / SAP_METERING_ENTITY_ID raises RuntimeError so the
    pod fails readiness instead of silently disabling counters. Otherwise the
    process emits a one-time warning and starts normally, so dev/CI work
    without the SAP secrets. The runtime per-call soft check (_required_env)
    is preserved separately as defense in depth.
    """
    missing = _collect_missing_metering_env()
    if missing:
        if _enforcement_enabled():
            raise RuntimeError(
                "metering environment unset or empty: "
                + ", ".join(missing)
                + "; refusing to start"
            )
        _emit_env_warning_once(missing)
        return
    logger.info(
        "[METERING] env validated: system_role=%s entity_id=%s",
        _system_role(),
        _entity_id(),
    )


def extract_provider_from_model(model: str) -> str:
    """Return the canonical provider name for ``model``.

    Delegates to ``app.providers.llm.router._extract_provider`` so that the
    metering counter and span attribute (both named ``gen_ai.provider.name``
    on different surfaces) agree on every input. See review T1.
    """
    from app.providers.llm.router import _extract_provider

    return _extract_provider(model)


def report_operations_count(*, claims: object | None, value: int, origin: str) -> None:
    if value <= 0:
        return
    env = _required_env()
    if env is None:
        return
    system_role, entity_id = env
    _setup_metrics()
    if _ops_counter is None:
        return
    attrs = _ops_attrs(
        tenant_id=_get_tenant_id(claims),
        origin=origin or _ORIGIN_UNKNOWN,
        system_role=system_role,
        entity_id=entity_id,
    )
    try:
        _ops_counter.add(value, attrs)  # type: ignore[attr-defined]
    except Exception as e:
        logger.warning("[METERING] ops counter add failed: %s", e)


def report_token_usage(
    *,
    claims: object | None,
    model: str,
    provider: str,
    origin: str,
    input_tokens: int,
    output_tokens: int,
) -> None:
    env = _required_env()
    if env is None:
        return
    system_role, entity_id = env
    _setup_metrics()
    tenant_id = _get_tenant_id(claims)
    attrs = _token_attrs(
        tenant_id=tenant_id,
        origin=origin or _ORIGIN_UNKNOWN,
        system_role=system_role,
        entity_id=entity_id,
        provider=provider or "unknown",
        model=model or "",
    )
    if input_tokens and _input_counter is not None:
        try:
            _input_counter.add(int(input_tokens), attrs)  # type: ignore[attr-defined]
        except Exception as e:
            logger.warning("[METERING] input token counter add failed: %s", e)
    if output_tokens and _output_counter is not None:
        try:
            _output_counter.add(int(output_tokens), attrs)  # type: ignore[attr-defined]
        except Exception as e:
            logger.warning("[METERING] output token counter add failed: %s", e)


def report_step_count(*, claims: object | None, origin: str) -> None:
    counter = get_step_counter()
    total = counter.get_total_actions()
    if total <= 0:
        logger.warning(
            "[METERING] Zero total actions; falling back to 1 to avoid lost request"
        )
        total = 1
    report_operations_count(claims=claims, value=total, origin=origin)
