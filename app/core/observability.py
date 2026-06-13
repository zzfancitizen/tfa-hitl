from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager, contextmanager
from typing import AsyncGenerator, Generator

from opentelemetry import trace
from sap_cloud_sdk.core.telemetry import (
    GenAIOperation,
    add_span_attribute,
    chat_span,
    context_overlay,
    invoke_agent_span,
)

logger = logging.getLogger(__name__)

_TRACER_NAME = "treasury-transaction-agent"


@asynccontextmanager
async def track_operation(
    name: str,
    *,
    context_id: str = "",
    operation: GenAIOperation | None = GenAIOperation.INVOKE_AGENT,
    **attributes: str,
) -> AsyncGenerator[trace.Span, None]:
    """Wrap an async operation with an OTel span and duration logging.

    Delegates span creation to sap_cloud_sdk context_overlay, adds
    duration measurement and structured log lines on success/failure.

    When ``operation`` is None, bypasses ``context_overlay`` and creates
    a plain OTel span — use this for generic outer wrappers like
    ``request_lifecycle`` that should NOT carry GenAI semantics.
    """
    all_attrs: dict[str, str] = {"context_id": context_id, **attributes}
    start = time.perf_counter()
    if operation is None:
        tracer = trace.get_tracer(_TRACER_NAME)
        span_cm = tracer.start_as_current_span(name, attributes=all_attrs)
    else:
        span_cm = context_overlay(operation, attributes=all_attrs)
    with span_cm as span:
        span.update_name(name)
        try:
            yield span
        except Exception:
            duration_ms = (time.perf_counter() - start) * 1000
            add_span_attribute("duration_ms", f"{duration_ms:.1f}")
            logger.error(
                "operation.failed",
                extra={
                    "operation": name,
                    "duration_ms": f"{duration_ms:.1f}",
                    "context_id": context_id,
                    **attributes,
                },
            )
            raise
        else:
            duration_ms = (time.perf_counter() - start) * 1000
            add_span_attribute("duration_ms", f"{duration_ms:.1f}")
            logger.info(
                "operation.completed",
                extra={
                    "operation": name,
                    "duration_ms": f"{duration_ms:.1f}",
                    "context_id": context_id,
                    **attributes,
                },
            )


@contextmanager
def track_operation_sync(
    name: str,
    *,
    context_id: str = "",
    operation: GenAIOperation | None = GenAIOperation.INVOKE_AGENT,
    **attributes: str,
) -> Generator[trace.Span, None, None]:
    """Sync version of track_operation for non-async code paths."""
    all_attrs: dict[str, str] = {"context_id": context_id, **attributes}
    start = time.perf_counter()
    if operation is None:
        tracer = trace.get_tracer(_TRACER_NAME)
        span_cm = tracer.start_as_current_span(name, attributes=all_attrs)
    else:
        span_cm = context_overlay(operation, attributes=all_attrs)
    with span_cm as span:
        span.update_name(name)
        try:
            yield span
        except Exception:
            duration_ms = (time.perf_counter() - start) * 1000
            add_span_attribute("duration_ms", f"{duration_ms:.1f}")
            logger.error(
                "operation.failed",
                extra={
                    "operation": name,
                    "duration_ms": f"{duration_ms:.1f}",
                    "context_id": context_id,
                    **attributes,
                },
            )
            raise
        else:
            duration_ms = (time.perf_counter() - start) * 1000
            add_span_attribute("duration_ms", f"{duration_ms:.1f}")
            logger.info(
                "operation.completed",
                extra={
                    "operation": name,
                    "duration_ms": f"{duration_ms:.1f}",
                    "context_id": context_id,
                    **attributes,
                },
            )


class _OperationTracker:
    """Manual span lifecycle for use in async generators.

    Unlike track_operation (context-manager based), this does NOT attach
    the span to OTel context, so it is safe across yield boundaries
    where ContextVar attach/detach would fail.
    """

    def __init__(
        self,
        name: str,
        context_id: str,
        attributes: dict[str, str],
    ) -> None:
        self._name = name
        self._context_id = context_id
        self._attributes = attributes
        self._span: trace.Span | None = None
        self._start: float = 0.0

    def start(self) -> trace.Span:
        tracer = trace.get_tracer(_TRACER_NAME)
        all_attrs: dict[str, str] = {
            "context_id": self._context_id,
            **self._attributes,
        }
        self._span = tracer.start_span(self._name, attributes=all_attrs)
        self._start = time.perf_counter()
        return self._span

    def finish(self, *, error: BaseException | None = None) -> None:
        if self._span is None:
            return
        duration_ms = (time.perf_counter() - self._start) * 1000
        self._span.set_attribute("duration_ms", f"{duration_ms:.1f}")
        if error is not None:
            from opentelemetry.trace import Status, StatusCode

            self._span.set_status(Status(StatusCode.ERROR, str(error)))
            self._span.record_exception(error)
            logger.error(
                "operation.failed",
                extra={
                    "operation": self._name,
                    "duration_ms": f"{duration_ms:.1f}",
                    "context_id": self._context_id,
                    **self._attributes,
                },
            )
        else:
            logger.info(
                "operation.completed",
                extra={
                    "operation": self._name,
                    "duration_ms": f"{duration_ms:.1f}",
                    "context_id": self._context_id,
                    **self._attributes,
                },
            )
        self._span.end()
        self._span = None


def track_operation_generator(
    name: str, *, context_id: str = "", **attributes: str
) -> _OperationTracker:
    """Create a tracker safe for use in async generators.

    Usage::

        tracker = track_operation_generator("my_stream", context_id=ctx)
        span = tracker.start()
        try:
            yield event_1
            yield event_2
        except Exception as exc:
            tracker.finish(error=exc)
            raise
        finally:
            tracker.finish()
    """
    return _OperationTracker(name, context_id, attributes)


@asynccontextmanager
async def track_agent_invocation(
    *,
    agent_name: str,
    context_id: str,
    provider: str = "sap-aicore",
    **attributes: str,
) -> AsyncGenerator[trace.Span, None]:
    """Top-level parent span for one agent turn. Use in stream() / invoke()."""
    all_attrs: dict[str, str] = {"context_id": context_id, **attributes}
    start = time.perf_counter()
    with invoke_agent_span(
        provider=provider,
        agent_name=agent_name,
        conversation_id=context_id,
        attributes=all_attrs,
        propagate=True,
    ) as span:
        try:
            yield span
        except Exception:
            duration_ms = (time.perf_counter() - start) * 1000
            add_span_attribute("duration_ms", f"{duration_ms:.1f}")
            logger.error(
                "agent_invocation.failed",
                extra={
                    "agent_name": agent_name,
                    "duration_ms": f"{duration_ms:.1f}",
                    "context_id": context_id,
                },
            )
            raise
        else:
            duration_ms = (time.perf_counter() - start) * 1000
            add_span_attribute("duration_ms", f"{duration_ms:.1f}")
            logger.info(
                "agent_invocation.completed",
                extra={
                    "agent_name": agent_name,
                    "duration_ms": f"{duration_ms:.1f}",
                    "context_id": context_id,
                },
            )


@asynccontextmanager
async def track_llm_call(
    *,
    model: str,
    context_id: str,
    agent_name: str,
    provider: str = "sap-aicore",
) -> AsyncGenerator[trace.Span, None]:
    """Per-LLM-call child span. Use to wrap a single self.llm.ainvoke(...)."""
    start = time.perf_counter()
    with chat_span(model=model, provider=provider, conversation_id=context_id) as span:
        span.set_attribute("gen_ai.agent.name", agent_name)
        try:
            yield span
        except Exception:
            duration_ms = (time.perf_counter() - start) * 1000
            span.set_attribute("duration_ms", f"{duration_ms:.1f}")
            raise
        else:
            duration_ms = (time.perf_counter() - start) * 1000
            span.set_attribute("duration_ms", f"{duration_ms:.1f}")


class _AgentInvocationTracker:
    """Generator-safe variant of track_agent_invocation.

    Mirrors _OperationTracker: bypasses the SDK's invoke_agent_span CM
    entirely and uses tracer.start_span(...) (no current-context attach)
    + span.end() so it is safe across yield boundaries in async
    generators where ContextVar attach/detach would fail.

    Manually replicates the GenAI semantic-convention attributes that
    invoke_agent_span would have set.
    """

    def __init__(
        self,
        *,
        agent_name: str,
        context_id: str,
        provider: str,
        attributes: dict[str, str],
    ) -> None:
        self._agent_name = agent_name
        self._context_id = context_id
        self._provider = provider
        self._attributes = attributes
        self._span: trace.Span | None = None
        self._start: float = 0.0

    def start(self) -> trace.Span:
        tracer = trace.get_tracer(_TRACER_NAME)
        span_attrs: dict[str, str] = {
            "gen_ai.operation.name": "invoke_agent",
            "gen_ai.provider.name": self._provider,
            "gen_ai.agent.name": self._agent_name,
            "gen_ai.conversation.id": self._context_id,
            "context_id": self._context_id,
            **self._attributes,
        }
        try:
            from sap_cloud_sdk.core.telemetry.constants import ATTR_SAP_TENANT_ID
            from sap_cloud_sdk.core.telemetry.telemetry import get_tenant_id

            tenant_id = get_tenant_id()
            if tenant_id:
                span_attrs[ATTR_SAP_TENANT_ID] = tenant_id
        except ImportError:
            pass
        self._span = tracer.start_span(
            f"invoke_agent {self._agent_name}",
            kind=trace.SpanKind.CLIENT,
            attributes=span_attrs,
        )
        self._start = time.perf_counter()
        return self._span

    def finish(self, *, error: BaseException | None = None) -> None:
        if self._span is None:
            return
        duration_ms = (time.perf_counter() - self._start) * 1000
        self._span.set_attribute("duration_ms", f"{duration_ms:.1f}")
        if error is not None:
            from opentelemetry.trace import Status, StatusCode

            self._span.set_status(Status(StatusCode.ERROR, str(error)))
            self._span.record_exception(error)
            logger.error(
                "agent_invocation.failed",
                extra={
                    "agent_name": self._agent_name,
                    "duration_ms": f"{duration_ms:.1f}",
                    "context_id": self._context_id,
                },
            )
        else:
            logger.info(
                "agent_invocation.completed",
                extra={
                    "agent_name": self._agent_name,
                    "duration_ms": f"{duration_ms:.1f}",
                    "context_id": self._context_id,
                },
            )
        self._span.end()
        self._span = None


def track_agent_invocation_generator(
    *,
    agent_name: str,
    context_id: str,
    provider: str = "sap-aicore",
    **attributes: str,
) -> _AgentInvocationTracker:
    """Create an agent-invocation tracker safe for use in async generators."""
    return _AgentInvocationTracker(
        agent_name=agent_name,
        context_id=context_id,
        provider=provider,
        attributes=attributes,
    )


def _normalize_model_name(name: str) -> frozenset[str]:
    stripped = (
        name.removeprefix("sap/").removeprefix("anthropic--").removeprefix("openai--")
    )
    parts = stripped.replace("_", "-").lower().split("-")
    tokens: list[str] = []
    i = 0
    while i < len(parts):
        if parts[i].isdigit() and i + 1 < len(parts) and parts[i + 1].isdigit():
            tokens.append(f"{parts[i]}.{parts[i + 1]}")
            i += 2
        else:
            tokens.append(parts[i])
            i += 1
    return frozenset(tokens)


def _detect_fallback(
    *,
    model_used: str,
    primary_model: str,
    tier_models: frozenset[str] | None,
) -> bool:
    if model_used == "unknown":
        return False
    if tier_models:
        used_norm = _normalize_model_name(model_used)
        return not any(
            used_norm == _normalize_model_name(candidate) for candidate in tier_models
        )
    return _normalize_model_name(model_used) != _normalize_model_name(primary_model)


def _emit_token_metering(
    *,
    model_used: str,
    usage: object,
) -> None:
    try:
        from app.core.metering import (
            extract_provider_from_model,
            get_metering_context,
            report_token_usage,
        )

        ctx = get_metering_context()
        report_token_usage(
            claims=ctx.claims,
            model=model_used,
            provider=extract_provider_from_model(model_used),
            origin=ctx.origin,
            input_tokens=int(usage.prompt_tokens),
            output_tokens=int(usage.completion_tokens),
        )
    except Exception as e:
        logger.warning("[METERING] Failed to record token metrics: %s", e)


def _set_llm_span_attributes(
    *,
    model_used: str,
    model_group: str,
    was_fallback: bool,
    primary_model: str,
    usage: object,
) -> None:
    add_span_attribute("llm.model_used", model_used)
    add_span_attribute("llm.model_group", model_group)
    add_span_attribute("llm.fallback_activated", str(was_fallback).lower())
    add_span_attribute("gen_ai.usage.input_tokens", str(usage.prompt_tokens))
    add_span_attribute("gen_ai.usage.output_tokens", str(usage.completion_tokens))
    add_span_attribute("gen_ai.usage.cache_read_tokens", str(usage.cache_read_tokens))
    add_span_attribute(
        "gen_ai.usage.cache_creation_tokens", str(usage.cache_creation_tokens)
    )
    if was_fallback:
        add_span_attribute("llm.primary_model", primary_model)


def _log_llm_completion(
    *,
    model_used: str,
    model_group: str,
    agent_name: str,
    primary_model: str,
    was_fallback: bool,
    usage: object,
    llm_call_sequence: int,
) -> None:
    token_extra = {
        "prompt_tokens": usage.prompt_tokens,
        "completion_tokens": usage.completion_tokens,
        "total_tokens": usage.total_tokens,
        "cache_read_tokens": usage.cache_read_tokens,
        "cache_creation_tokens": usage.cache_creation_tokens,
        "cost_usd": f"{usage.cost_usd:.6f}",
        "llm_call_sequence": llm_call_sequence,
    }
    if was_fallback:
        logger.warning(
            "llm.fallback.activated",
            extra={
                "model_used": model_used,
                "primary_model": primary_model,
                "model_group": model_group,
                "agent_name": agent_name,
                "was_fallback": True,
                **token_extra,
            },
        )
        return
    logger.info(
        "llm.call.completed",
        extra={
            "model_used": model_used,
            "model_group": model_group,
            "agent_name": agent_name,
            "was_fallback": False,
            **token_extra,
        },
    )


def record_llm_completion(
    *,
    response: object,
    model_group: str,
    primary_model: str,
    agent_name: str,
    tier_models: frozenset[str] | None = None,
) -> None:
    from app.core.token_usage import (
        extract_token_usage,
        record_global_usage,
        record_token_usage,
    )

    model_used = str(getattr(response, "model", None) or "unknown")
    was_fallback = _detect_fallback(
        model_used=model_used,
        primary_model=primary_model,
        tier_models=tier_models,
    )
    usage = extract_token_usage(response, model_name=model_used, agent_name=agent_name)
    record_token_usage(usage)
    llm_call_sequence = record_global_usage(usage)
    _emit_token_metering(model_used=model_used, usage=usage)
    _set_llm_span_attributes(
        model_used=model_used,
        model_group=model_group,
        was_fallback=was_fallback,
        primary_model=primary_model,
        usage=usage,
    )
    _log_llm_completion(
        model_used=model_used,
        model_group=model_group,
        agent_name=agent_name,
        primary_model=primary_model,
        was_fallback=was_fallback,
        usage=usage,
        llm_call_sequence=llm_call_sequence,
    )


def on_llm_success(kwargs: dict[str, object], response: object) -> None:
    from app.core.token_usage import extract_token_usage

    model_used = str(kwargs.get("model", "unknown"))
    litellm_params = kwargs.get("litellm_params", {})
    model_requested = str(
        litellm_params.get("model", model_used)
        if isinstance(litellm_params, dict)
        else model_used
    )
    was_fallback = model_used != model_requested
    usage = extract_token_usage(response, model_name=model_used, agent_name="")
    token_extra = {
        "prompt_tokens": usage.prompt_tokens,
        "completion_tokens": usage.completion_tokens,
        "total_tokens": usage.total_tokens,
        "cache_read_tokens": usage.cache_read_tokens,
        "cache_creation_tokens": usage.cache_creation_tokens,
        "cost_usd": f"{usage.cost_usd:.6f}",
    }
    if was_fallback:
        logger.warning(
            "llm.call.completed",
            extra={
                "model_requested": model_requested,
                "model_used": model_used,
                "was_fallback": True,
                **token_extra,
            },
        )
    else:
        logger.info(
            "llm.call.completed",
            extra={
                "model_requested": model_requested,
                "model_used": model_used,
                "was_fallback": False,
                **token_extra,
            },
        )


def on_llm_failure(kwargs: dict[str, object], exception: object) -> None:
    model = str(kwargs.get("model", "unknown"))
    status_code = getattr(exception, "status_code", None)
    response_body = getattr(exception, "response", None)
    body_text = ""
    if response_body is not None:
        body_text = str(getattr(response_body, "text", ""))[:500]
    logger.error(
        "llm.call.failed",
        extra={
            "model": model,
            "error": str(exception)[:500],
            "error_type": type(exception).__name__,
            "status_code": status_code,
            "response_body": body_text,
            "num_retries": kwargs.get("num_retries", "unknown"),
        },
    )


def register_fallback_callbacks() -> None:
    import litellm

    if on_llm_success not in litellm.success_callback:
        litellm.success_callback.append(on_llm_success)
    if on_llm_failure not in litellm.failure_callback:
        litellm.failure_callback.append(on_llm_failure)
    logger.info("llm.fallback_callbacks.registered")
