from __future__ import annotations

import logging
import threading
from contextvars import ContextVar, Token

from pydantic import BaseModel, ConfigDict

logger = logging.getLogger(__name__)


class LlmTokenUsage(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cache_read_tokens: int = 0
    cache_creation_tokens: int = 0
    cost_usd: float = 0.0
    model_name: str = ""
    agent_name: str = ""


class LlmTokenUsageSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    llm_call_count: int = 0
    total_prompt_tokens: int = 0
    total_completion_tokens: int = 0
    total_tokens: int = 0
    total_cache_read_tokens: int = 0
    total_cache_creation_tokens: int = 0
    total_cost_usd: float = 0.0


def _safe_completion_cost(response: object) -> float:
    try:
        import litellm

        return float(litellm.completion_cost(completion_response=response))
    except Exception:
        return 0.0


def _extract_cache_tokens(usage: object) -> tuple[int, int]:
    read_raw = getattr(usage, "cache_read_input_tokens", None)
    creation_raw = getattr(usage, "cache_creation_input_tokens", None)
    if read_raw or creation_raw:
        return int(read_raw or 0), int(creation_raw or 0)
    details = getattr(usage, "prompt_tokens_details", None)
    if details is not None:
        read = getattr(details, "cached_tokens", None)
        creation = getattr(details, "cache_creation_tokens", None)
        if read is not None or creation is not None:
            return int(read or 0), int(creation or 0)
    return int(read_raw or 0), int(creation_raw or 0)


def extract_token_usage(
    response: object, *, model_name: str, agent_name: str
) -> LlmTokenUsage:
    usage = getattr(response, "usage", None)
    if usage is None:
        return LlmTokenUsage(model_name=model_name, agent_name=agent_name)
    prompt = int(getattr(usage, "prompt_tokens", 0) or 0)
    completion = int(getattr(usage, "completion_tokens", 0) or 0)
    total = int(getattr(usage, "total_tokens", 0) or 0)
    cache_read, cache_creation = _extract_cache_tokens(usage)
    cost = _safe_completion_cost(response)
    return LlmTokenUsage(
        prompt_tokens=prompt,
        completion_tokens=completion,
        total_tokens=total,
        cache_read_tokens=cache_read,
        cache_creation_tokens=cache_creation,
        cost_usd=cost,
        model_name=model_name,
        agent_name=agent_name,
    )


def merge_usage(
    summary: LlmTokenUsageSummary, usage: LlmTokenUsage
) -> LlmTokenUsageSummary:
    return LlmTokenUsageSummary(
        llm_call_count=summary.llm_call_count + 1,
        total_prompt_tokens=summary.total_prompt_tokens + usage.prompt_tokens,
        total_completion_tokens=summary.total_completion_tokens
        + usage.completion_tokens,
        total_tokens=summary.total_tokens + usage.total_tokens,
        total_cache_read_tokens=summary.total_cache_read_tokens
        + usage.cache_read_tokens,
        total_cache_creation_tokens=summary.total_cache_creation_tokens
        + usage.cache_creation_tokens,
        total_cost_usd=summary.total_cost_usd + usage.cost_usd,
    )


_request_usage: ContextVar[LlmTokenUsageSummary] = ContextVar(
    "request_token_usage", default=LlmTokenUsageSummary()
)


def reset_request_usage() -> Token[LlmTokenUsageSummary]:
    return _request_usage.set(LlmTokenUsageSummary())


def record_token_usage(usage: LlmTokenUsage) -> None:
    current = _request_usage.get()
    _request_usage.set(merge_usage(current, usage))


def get_request_usage_summary() -> LlmTokenUsageSummary:
    return _request_usage.get()


def get_current_llm_call_count() -> int:
    return _request_usage.get().llm_call_count


def snapshot_usage() -> LlmTokenUsageSummary:
    return _request_usage.get()


def compute_usage_delta(
    before: LlmTokenUsageSummary, after: LlmTokenUsageSummary
) -> LlmTokenUsageSummary:
    return LlmTokenUsageSummary(
        llm_call_count=after.llm_call_count - before.llm_call_count,
        total_prompt_tokens=after.total_prompt_tokens - before.total_prompt_tokens,
        total_completion_tokens=after.total_completion_tokens
        - before.total_completion_tokens,
        total_tokens=after.total_tokens - before.total_tokens,
        total_cache_read_tokens=after.total_cache_read_tokens
        - before.total_cache_read_tokens,
        total_cache_creation_tokens=after.total_cache_creation_tokens
        - before.total_cache_creation_tokens,
        total_cost_usd=after.total_cost_usd - before.total_cost_usd,
    )


def log_request_usage_summary(
    *,
    agent_name: str,
    context_id: str,
    usage_override: LlmTokenUsageSummary | None = None,
) -> None:
    summary = (
        usage_override if usage_override is not None else get_request_usage_summary()
    )
    if summary.llm_call_count == 0:
        return
    logger.info(
        "agent.token_usage_summary",
        extra={
            "agent_name": agent_name,
            "context_id": context_id,
            "llm_calls": summary.llm_call_count,
            "total_prompt_tokens": summary.total_prompt_tokens,
            "total_completion_tokens": summary.total_completion_tokens,
            "total_tokens": summary.total_tokens,
            "total_cache_read_tokens": summary.total_cache_read_tokens,
            "total_cache_creation_tokens": summary.total_cache_creation_tokens,
            "total_cost_usd": f"{summary.total_cost_usd:.6f}",
        },
    )


class _GlobalUsageAccumulator:
    """Thread-safe accumulator that survives ContextVar boundaries.

    ContextVar copies in asyncio.create_task or thread pools prevent
    sub-agent LLM calls from propagating back to the parent context.
    This accumulator uses a lock so all callers share the same state.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._summary = LlmTokenUsageSummary()
        self._call_sequence: int = 0

    def reset(self) -> None:
        with self._lock:
            self._summary = LlmTokenUsageSummary()
            self._call_sequence = 0

    def record(self, usage: LlmTokenUsage) -> int:
        with self._lock:
            self._summary = merge_usage(self._summary, usage)
            self._call_sequence += 1
            return self._call_sequence

    def get_summary(self) -> LlmTokenUsageSummary:
        with self._lock:
            return self._summary


_global_usage = _GlobalUsageAccumulator()


def reset_global_usage() -> None:
    _global_usage.reset()


def record_global_usage(usage: LlmTokenUsage) -> int:
    return _global_usage.record(usage)


def get_global_usage_summary() -> LlmTokenUsageSummary:
    return _global_usage.get_summary()
