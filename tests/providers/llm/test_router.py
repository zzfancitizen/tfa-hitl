from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.providers.llm.router import (
    _build_model_list,
    build_router,
    create_agent_llm,
)
from app.providers.llm.types import ModelConfig, ModelDeployment, RouterConfig


def _sample_config() -> ModelConfig:
    return ModelConfig(
        capable=(
            ModelDeployment(model="sap/anthropic--claude-4.6-sonnet", priority=1),
            ModelDeployment(model="sap/anthropic--claude-4.6-opus", priority=2),
            ModelDeployment(model="sap/openai--gpt-4o", priority=3),
        ),
        fast=(
            ModelDeployment(model="sap/anthropic--claude-4.6-haiku", priority=1),
            ModelDeployment(model="sap/openai--gpt-4o-mini", priority=2),
        ),
        router=RouterConfig(
            num_retries=2, timeout=30.0, allowed_fails=3, cooldown_time=60.0
        ),
    )


def _sample_config_with_tiers() -> ModelConfig:
    return ModelConfig(
        capable=(ModelDeployment(model="sap/anthropic--claude-4.6-opus", priority=1),),
        fast=(ModelDeployment(model="sap/anthropic--claude-4.6-sonnet", priority=1),),
        agent_tiers={
            "supervisor": "fast",
            "proposal": "fast",
            "changer": "fast",
        },
        router=RouterConfig(
            num_retries=2, timeout=30.0, allowed_fails=3, cooldown_time=60.0
        ),
    )


class TestBuildModelList:
    def test_includes_both_tiers(self) -> None:
        ml = _build_model_list(_sample_config())
        tier_names = {entry["model_name"] for entry in ml}
        assert tier_names == {"capable", "fast"}

    def test_capable_entries_count(self) -> None:
        ml = _build_model_list(_sample_config())
        capable = [e for e in ml if e["model_name"] == "capable"]
        assert len(capable) == 3

    def test_fast_entries_count(self) -> None:
        ml = _build_model_list(_sample_config())
        fast = [e for e in ml if e["model_name"] == "fast"]
        assert len(fast) == 2

    def test_entry_format(self) -> None:
        ml = _build_model_list(_sample_config())
        first = ml[0]
        assert "model_name" in first
        assert "litellm_params" in first
        assert "model" in first["litellm_params"]

    def test_priority_preserved(self) -> None:
        ml = _build_model_list(_sample_config())
        capable = [e for e in ml if e["model_name"] == "capable"]
        assert (
            capable[0]["litellm_params"]["model"] == "sap/anthropic--claude-4.6-sonnet"
        )

    def test_empty_config(self) -> None:
        ml = _build_model_list(ModelConfig())
        assert ml == []

    def test_anthropic_models_include_cache_headers(self) -> None:
        ml = _build_model_list(_sample_config())
        anthropic_entries = [
            e for e in ml if "anthropic" in str(e["litellm_params"]["model"])
        ]
        assert len(anthropic_entries) > 0
        for entry in anthropic_entries:
            headers = entry["litellm_params"].get("extra_headers", {})
            assert "anthropic-beta" in headers
            assert "prompt-caching-2024-07-31" in headers["anthropic-beta"]

    def test_non_anthropic_models_have_no_cache_headers(self) -> None:
        ml = _build_model_list(_sample_config())
        non_anthropic = [
            e for e in ml if "anthropic" not in str(e["litellm_params"]["model"])
        ]
        assert len(non_anthropic) > 0
        for entry in non_anthropic:
            headers = entry["litellm_params"].get("extra_headers", {})
            assert "anthropic-beta" not in headers


class TestBuildRouter:
    @patch("app.providers.llm.router.Router")
    def test_standard_router_has_fallbacks(self, mock_router_cls: MagicMock) -> None:
        build_router(_sample_config(), is_write_agent=False)
        call_kwargs = mock_router_cls.call_args[1]
        assert call_kwargs["fallbacks"] == [{"capable": ["fast"]}]

    @patch("app.providers.llm.router.Router")
    def test_strict_router_has_no_fallbacks(self, mock_router_cls: MagicMock) -> None:
        build_router(_sample_config(), is_write_agent=True)
        call_kwargs = mock_router_cls.call_args[1]
        assert call_kwargs["fallbacks"] == []

    @patch("app.providers.llm.router.Router")
    def test_router_receives_config_params(self, mock_router_cls: MagicMock) -> None:
        build_router(_sample_config(), is_write_agent=False)
        call_kwargs = mock_router_cls.call_args[1]
        assert call_kwargs["num_retries"] == 2
        assert call_kwargs["timeout"] == 30.0
        assert call_kwargs["allowed_fails"] == 3
        assert call_kwargs["cooldown_time"] == 60.0

    @patch("app.providers.llm.router.Router")
    def test_router_receives_full_model_list(self, mock_router_cls: MagicMock) -> None:
        build_router(_sample_config(), is_write_agent=False)
        call_kwargs = mock_router_cls.call_args[1]
        assert len(call_kwargs["model_list"]) == 5

    def test_empty_config_returns_none(self) -> None:
        result = build_router(ModelConfig(), is_write_agent=False)
        assert result is None


class TestCreateAgentLlm:
    @patch("app.providers.llm.router.build_router")
    @patch("app.providers.llm.router.load_model_config")
    def test_supervisor_gets_standard_policy(
        self, mock_load: MagicMock, mock_build: MagicMock
    ) -> None:
        mock_load.return_value = _sample_config()
        mock_build.return_value = MagicMock()
        create_agent_llm("supervisor")
        mock_build.assert_called_once_with(_sample_config(), is_write_agent=False)

    @patch("app.providers.llm.router.build_router")
    @patch("app.providers.llm.router.load_model_config")
    def test_proposal_gets_standard_policy(
        self, mock_load: MagicMock, mock_build: MagicMock
    ) -> None:
        mock_load.return_value = _sample_config()
        mock_build.return_value = MagicMock()
        create_agent_llm("proposal")
        mock_build.assert_called_once_with(_sample_config(), is_write_agent=False)

    @patch("app.providers.llm.router.build_router")
    @patch("app.providers.llm.router.load_model_config")
    def test_changer_gets_strict_policy(
        self, mock_load: MagicMock, mock_build: MagicMock
    ) -> None:
        mock_load.return_value = _sample_config()
        mock_build.return_value = MagicMock()
        create_agent_llm("changer")
        mock_build.assert_called_once_with(_sample_config(), is_write_agent=True)

    @patch("app.providers.llm.router.build_router")
    @patch("app.providers.llm.router.load_model_config")
    def test_unknown_agent_raises(
        self, mock_load: MagicMock, mock_build: MagicMock
    ) -> None:
        mock_load.return_value = _sample_config()
        with pytest.raises(ValueError, match="Unknown agent"):
            create_agent_llm("unknown_agent")

    @patch("app.providers.llm.router.load_model_config")
    def test_empty_config_falls_back_to_plain_chat_litellm(
        self, mock_load: MagicMock
    ) -> None:
        mock_load.return_value = ModelConfig()
        llm = create_agent_llm("supervisor")
        from langchain_litellm import ChatLiteLLM

        assert isinstance(llm, ChatLiteLLM)

    @patch("app.providers.llm.router.load_model_config")
    def test_fallback_logs_warning_about_disabled_metering(
        self, mock_load: MagicMock
    ) -> None:
        mock_load.return_value = ModelConfig()
        with patch("app.providers.llm.router.logger") as mock_logger:
            create_agent_llm("supervisor")

        assert mock_logger.warning.called, (
            "fallback path must emit logger.warning, not logger.info"
        )
        call_args = mock_logger.warning.call_args
        event = call_args.args[0] if call_args.args else ""
        extra = call_args.kwargs.get("extra", {})
        message_blob = f"{event} {extra}".lower()
        assert "fallback" in message_blob
        assert "metering" in message_blob or "token" in message_blob, (
            "warning must mention that token metering is disabled"
        )

    @patch("app.providers.llm.router.build_router")
    @patch("app.providers.llm.router.load_model_config")
    def test_accepts_explicit_config(
        self, mock_load: MagicMock, mock_build: MagicMock
    ) -> None:
        cfg = _sample_config()
        mock_build.return_value = MagicMock()
        create_agent_llm("supervisor", config=cfg)
        mock_load.assert_not_called()

    @patch("app.providers.llm.router.build_router")
    @patch("app.providers.llm.router.load_model_config")
    def test_returns_router_backed_llm_when_config_has_models(
        self, mock_load: MagicMock, mock_build: MagicMock
    ) -> None:
        mock_load.return_value = _sample_config()
        mock_router = MagicMock()
        mock_build.return_value = mock_router
        llm = create_agent_llm("supervisor")
        from app.providers.llm.router import RouterChatLiteLLM

        assert isinstance(llm, RouterChatLiteLLM)

    @patch("app.providers.llm.router.build_router")
    @patch("app.providers.llm.router.load_model_config")
    def test_supervisor_uses_fast_tier_when_configured(
        self, mock_load: MagicMock, mock_build: MagicMock
    ) -> None:
        mock_load.return_value = _sample_config_with_tiers()
        mock_router = MagicMock()
        mock_build.return_value = mock_router
        llm = create_agent_llm("supervisor")
        assert llm.model == "fast"

    @patch("app.providers.llm.router.build_router")
    @patch("app.providers.llm.router.load_model_config")
    def test_proposal_uses_fast_tier_when_configured(
        self, mock_load: MagicMock, mock_build: MagicMock
    ) -> None:
        mock_load.return_value = _sample_config_with_tiers()
        mock_router = MagicMock()
        mock_build.return_value = mock_router
        llm = create_agent_llm("proposal")
        assert llm.model == "fast"

    @patch("app.providers.llm.router.build_router")
    @patch("app.providers.llm.router.load_model_config")
    def test_agent_not_in_tiers_defaults_to_capable(
        self, mock_load: MagicMock, mock_build: MagicMock
    ) -> None:
        config = ModelConfig(
            capable=(
                ModelDeployment(model="sap/anthropic--claude-4.6-opus", priority=1),
            ),
            fast=(
                ModelDeployment(model="sap/anthropic--claude-4.6-sonnet", priority=1),
            ),
            agent_tiers={"proposal": "fast"},
        )
        mock_load.return_value = config
        mock_router = MagicMock()
        mock_build.return_value = mock_router
        llm = create_agent_llm("supervisor")
        assert llm.model == "capable"

    @patch("app.providers.llm.router.build_router")
    @patch("app.providers.llm.router.load_model_config")
    def test_no_agent_tiers_key_defaults_all_to_capable(
        self, mock_load: MagicMock, mock_build: MagicMock
    ) -> None:
        mock_load.return_value = _sample_config()
        mock_router = MagicMock()
        mock_build.return_value = mock_router
        llm = create_agent_llm("supervisor")
        assert llm.model == "capable"


def _fake_litellm_response() -> dict[str, object]:
    return {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "choices": [
            {
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": "hello",
                    "tool_calls": None,
                    "function_call": None,
                },
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": 10,
            "completion_tokens": 5,
            "total_tokens": 15,
        },
    }


class TestRouterChatLiteLLM:
    @pytest.mark.asyncio
    async def test_acompletion_delegates_to_router(self) -> None:
        from litellm import ModelResponse

        from app.providers.llm.router import RouterChatLiteLLM

        mock_router = MagicMock()
        response = ModelResponse(**_fake_litellm_response())
        mock_router.acompletion = AsyncMock(return_value=response)
        llm = RouterChatLiteLLM(model="capable", _router=mock_router)
        from langchain_core.messages import HumanMessage

        result = await llm.ainvoke([HumanMessage(content="test")])
        mock_router.acompletion.assert_called_once()
        call_kwargs = mock_router.acompletion.call_args[1]
        assert call_kwargs["model"] == "capable"
        assert result.content == "hello"

    @pytest.mark.asyncio
    async def test_acompletion_calls_record_llm_completion(self) -> None:
        from litellm import ModelResponse

        from app.providers.llm.router import RouterChatLiteLLM

        mock_router = MagicMock()
        response = ModelResponse(**_fake_litellm_response())
        mock_router.acompletion = AsyncMock(return_value=response)
        llm = RouterChatLiteLLM(
            model="capable",
            _router=mock_router,
            _agent_name="supervisor",
            _primary_model="sap/anthropic--claude-4.6-opus",
        )
        from langchain_core.messages import HumanMessage

        with patch("app.providers.llm.router.record_llm_completion") as mock_record:
            await llm.ainvoke([HumanMessage(content="test")])
        mock_record.assert_called_once()
        call_kwargs = mock_record.call_args[1]
        assert call_kwargs["model_group"] == "capable"
        assert call_kwargs["primary_model"] == "sap/anthropic--claude-4.6-opus"
        assert call_kwargs["agent_name"] == "supervisor"
