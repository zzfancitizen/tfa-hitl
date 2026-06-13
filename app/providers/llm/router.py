from __future__ import annotations

import logging
import os

from langchain_litellm import ChatLiteLLM
from litellm import Router

from app.core.observability import record_llm_completion
from app.providers.llm.config import load_model_config
from app.providers.llm.types import ModelConfig

logger = logging.getLogger(__name__)

_WRITE_AGENTS: frozenset[str] = frozenset(
    {"changer"}
)  # UPDATE: add new write agents here
_KNOWN_AGENTS: frozenset[str] = frozenset(
    {"supervisor", "proposal", "changer"}
)  # UPDATE: add new agent names here
_DEFAULT_MODEL = os.environ.get("LLM_MODEL", "sap/anthropic--claude-4.6-opus")


def _extract_provider(model: str) -> str:
    if not model:
        return "sap-aicore"
    lower = model.lower()
    if "anthropic" in lower or lower.startswith("claude"):
        return "anthropic"
    if (
        "openai" in lower
        or lower.startswith("gpt")
        or lower.startswith("o1")
        or lower.startswith("o3")
    ):
        return "openai"
    if "google" in lower or lower.startswith("gemini"):
        return "google"
    return "sap-aicore"


def _provider_for_llm(llm: object) -> str:
    model_name = (
        getattr(llm, "_primary_model", None)
        or getattr(llm, "model", None)
        or getattr(llm, "model_name", None)
        or ""
    )
    return _extract_provider(str(model_name))


_ANTHROPIC_CACHE_HEADERS: dict[str, str] = {
    "anthropic-beta": "prompt-caching-2024-07-31",
}


def _build_model_list(config: ModelConfig) -> list[dict[str, object]]:
    result: list[dict[str, object]] = []
    for tier_name, deployments in (
        ("capable", config.capable),
        ("fast", config.fast),
    ):
        for d in deployments:
            params: dict[str, object] = {"model": d.model}
            if "anthropic" in d.model:
                params["extra_headers"] = dict(_ANTHROPIC_CACHE_HEADERS)
            result.append(
                {
                    "model_name": tier_name,
                    "litellm_params": params,
                    "priority": d.priority,
                }
            )
    return result


def build_router(
    config: ModelConfig,
    *,
    is_write_agent: bool = False,
) -> Router | None:
    model_list = _build_model_list(config)
    if not model_list:
        return None
    fallbacks = [] if is_write_agent else [{"capable": ["fast"]}]
    return Router(
        model_list=model_list,
        fallbacks=fallbacks,
        num_retries=config.router.num_retries,
        timeout=config.router.timeout,
        allowed_fails=config.router.allowed_fails,
        cooldown_time=config.router.cooldown_time,
    )


class RouterChatLiteLLM(ChatLiteLLM):
    _router: Router | None = None
    _agent_name: str = ""
    _primary_model: str = ""
    _tier_models: frozenset[str] = frozenset()

    def __init__(
        self,
        *,
        _router: Router,
        _agent_name: str = "",
        _primary_model: str = "",
        _tier_models: frozenset[str] = frozenset(),
        **kwargs: object,
    ) -> None:
        super().__init__(**kwargs)
        self._router = _router
        self._agent_name = _agent_name
        self._primary_model = _primary_model
        self._tier_models = _tier_models

    async def acompletion_with_retry(
        self, run_manager: object | None = None, **kwargs: object
    ) -> object:
        if self._router is None:
            raise RuntimeError("Router not initialized")
        model = kwargs.get("model", "") or ""
        if "anthropic" in str(model) or "anthropic" in self._primary_model:
            headers = dict(kwargs.get("extra_headers", {}) or {})
            headers.update(_ANTHROPIC_CACHE_HEADERS)
            kwargs["extra_headers"] = headers
        response = await self._router.acompletion(**kwargs)
        record_llm_completion(
            response=response,
            model_group=str(self.model),
            primary_model=self._primary_model,
            agent_name=self._agent_name,
            tier_models=self._tier_models or None,
        )
        return response

    def completion_with_retry(
        self, run_manager: object | None = None, **kwargs: object
    ) -> object:
        if self._router is None:
            raise RuntimeError("Router not initialized")
        model = kwargs.get("model", "") or ""
        if "anthropic" in str(model) or "anthropic" in self._primary_model:
            headers = dict(kwargs.get("extra_headers", {}) or {})
            headers.update(_ANTHROPIC_CACHE_HEADERS)
            kwargs["extra_headers"] = headers
        response = self._router.completion(**kwargs)
        record_llm_completion(
            response=response,
            model_group=str(self.model),
            primary_model=self._primary_model,
            agent_name=self._agent_name,
            tier_models=self._tier_models or None,
        )
        return response


def create_agent_llm(
    agent_name: str,
    *,
    config: ModelConfig | None = None,
) -> ChatLiteLLM:
    if agent_name not in _KNOWN_AGENTS:
        raise ValueError(
            f"Unknown agent: {agent_name!r}. Expected one of {sorted(_KNOWN_AGENTS)}"
        )
    resolved_config = config or load_model_config()
    is_write = agent_name in _WRITE_AGENTS
    router = build_router(resolved_config, is_write_agent=is_write)
    if router is None:
        logger.warning(
            "llm.factory.fallback",
            extra={
                "agent": agent_name,
                "model": _DEFAULT_MODEL,
                "reason": "no router config; using bare ChatLiteLLM",
                "impact": "token metering disabled (record_llm_completion bypassed)",
            },
        )
        return ChatLiteLLM(model=_DEFAULT_MODEL)
    tier = resolved_config.agent_tiers.get(agent_name, "capable")
    tier_deployments = (
        resolved_config.fast if tier == "fast" else resolved_config.capable
    )
    primary_model = tier_deployments[0].model if tier_deployments else ""
    tier_models = frozenset(d.model for d in tier_deployments)
    logger.info(
        "llm.factory.created",
        extra={
            "agent": agent_name,
            "tier": tier,
            "is_write_agent": is_write,
            "has_tier_fallback": not is_write,
        },
    )
    return RouterChatLiteLLM(
        model=tier,
        _router=router,
        _agent_name=agent_name,
        _primary_model=primary_model,
        _tier_models=tier_models,
    )
