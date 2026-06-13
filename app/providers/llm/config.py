from __future__ import annotations

import logging
import os
from pathlib import Path

import yaml
from pydantic import ValidationError

from app.providers.llm.types import ModelConfig, ModelDeployment

logger = logging.getLogger(__name__)

_DEFAULT_PATH = Path(__file__).resolve().parents[3] / "config" / "models.yaml"
_ALLOWED_TOP_KEYS = frozenset({"capable", "fast", "agent_tiers", "router"})


def load_model_config(path: Path | None = None) -> ModelConfig:
    resolved = path or _DEFAULT_PATH
    if not resolved.exists():
        logger.info(
            "llm.config_loaded",
            extra={"source": str(resolved), "status": "default"},
        )
        return _config_from_env()
    return _parse_yaml(resolved)


def _parse_yaml(path: Path) -> ModelConfig:
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    unknown = set(raw.keys()) - _ALLOWED_TOP_KEYS
    if unknown:
        raise ValueError(f"Invalid model config in {path}: unexpected keys {unknown}")
    try:
        capable = tuple(
            ModelDeployment.model_validate(d) for d in raw.get("capable", [])
        )
        fast = tuple(ModelDeployment.model_validate(d) for d in raw.get("fast", []))
        router_raw = raw.get("router", {})
        agent_tiers = raw.get("agent_tiers", {})
        config = ModelConfig(
            capable=capable,
            fast=fast,
            agent_tiers=agent_tiers,
            **_router_kwargs(router_raw),
        )
    except (ValidationError, TypeError) as exc:
        raise ValueError(f"Invalid model config in {path}: {exc}") from exc
    logger.info(
        "llm.config_loaded",
        extra={
            "source": str(path),
            "status": "loaded",
            "capable_count": len(capable),
            "fast_count": len(fast),
        },
    )
    return config


def _router_kwargs(raw: dict[str, object]) -> dict[str, object]:
    if not raw:
        return {}
    from app.providers.llm.types import RouterConfig

    try:
        return {"router": RouterConfig.model_validate(raw)}
    except ValidationError as exc:
        raise ValueError(f"Invalid router config: {exc}") from exc


def _config_from_env() -> ModelConfig:
    model = os.environ.get("LLM_MODEL")
    if not model:
        logger.warning(
            "llm.config_missing",
            extra={"reason": "no config file and LLM_MODEL unset"},
        )
        return ModelConfig()
    return ModelConfig(
        capable=(ModelDeployment(model=model, priority=1),),
    )
