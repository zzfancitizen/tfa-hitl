from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.providers.llm.types import ModelConfig, ModelDeployment, RouterConfig


class TestModelDeployment:
    def test_valid_deployment(self) -> None:
        d = ModelDeployment(model="sap/anthropic--claude-4.6-sonnet", priority=1)
        assert d.model == "sap/anthropic--claude-4.6-sonnet"
        assert d.priority == 1

    def test_frozen(self) -> None:
        d = ModelDeployment(model="sap/anthropic--claude-4.6-sonnet", priority=1)
        with pytest.raises(ValidationError):
            d.model = "other"  # type: ignore[misc]

    def test_extra_fields_rejected(self) -> None:
        with pytest.raises(ValidationError):
            ModelDeployment(model="x", priority=1, unknown="bad")  # type: ignore[call-arg]

    def test_missing_model_rejected(self) -> None:
        with pytest.raises(ValidationError):
            ModelDeployment(priority=1)  # type: ignore[call-arg]

    def test_missing_priority_rejected(self) -> None:
        with pytest.raises(ValidationError):
            ModelDeployment(model="x")  # type: ignore[call-arg]


class TestRouterConfig:
    def test_defaults(self) -> None:
        rc = RouterConfig()
        assert rc.num_retries == 2
        assert rc.timeout == 120.0
        assert rc.allowed_fails == 3
        assert rc.cooldown_time == 60.0

    def test_custom_values(self) -> None:
        rc = RouterConfig(
            num_retries=5, timeout=30.0, allowed_fails=1, cooldown_time=10.0
        )
        assert rc.num_retries == 5
        assert rc.timeout == 30.0

    def test_frozen(self) -> None:
        rc = RouterConfig()
        with pytest.raises(ValidationError):
            rc.num_retries = 10  # type: ignore[misc]

    def test_extra_fields_rejected(self) -> None:
        with pytest.raises(ValidationError):
            RouterConfig(extra_field="bad")  # type: ignore[call-arg]


class TestModelConfig:
    def test_defaults(self) -> None:
        cfg = ModelConfig()
        assert cfg.capable == ()
        assert cfg.fast == ()
        assert isinstance(cfg.router, RouterConfig)
        assert cfg.write_agent_fallbacks_disabled is True

    def test_with_deployments(self) -> None:
        capable = (
            ModelDeployment(model="sap/anthropic--claude-4.6-sonnet", priority=1),
            ModelDeployment(model="sap/openai--gpt-4o", priority=2),
        )
        fast = (ModelDeployment(model="sap/anthropic--claude-4.6-haiku", priority=1),)
        cfg = ModelConfig(capable=capable, fast=fast)
        assert len(cfg.capable) == 2
        assert len(cfg.fast) == 1

    def test_frozen(self) -> None:
        cfg = ModelConfig()
        with pytest.raises(ValidationError):
            cfg.capable = ()  # type: ignore[misc]

    def test_extra_fields_rejected(self) -> None:
        with pytest.raises(ValidationError):
            ModelConfig(unknown="bad")  # type: ignore[call-arg]

    def test_deployments_sorted_by_priority(self) -> None:
        capable = (
            ModelDeployment(model="b", priority=2),
            ModelDeployment(model="a", priority=1),
        )
        cfg = ModelConfig(capable=capable)
        assert cfg.capable[0].model == "b"
        assert cfg.capable[1].model == "a"
