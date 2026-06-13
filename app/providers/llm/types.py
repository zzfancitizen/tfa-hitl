from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class ModelDeployment(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    model: str
    priority: int


class RouterConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    num_retries: int = 2
    timeout: float = 120.0
    allowed_fails: int = 3
    cooldown_time: float = 60.0


class ModelConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    capable: tuple[ModelDeployment, ...] = ()
    fast: tuple[ModelDeployment, ...] = ()
    agent_tiers: dict[str, str] = Field(default_factory=dict)
    router: RouterConfig = RouterConfig()
    write_agent_fallbacks_disabled: bool = True
