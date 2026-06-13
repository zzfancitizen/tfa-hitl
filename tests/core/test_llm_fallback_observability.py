from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from app.core.observability import (
    on_llm_failure,
    on_llm_success,
    record_llm_completion,
    register_fallback_callbacks,
)


class TestRecordLlmCompletion:
    def test_no_fallback_logs_info(self) -> None:
        response = MagicMock()
        response.model = "sap/anthropic--claude-4.6-opus"
        with patch("app.core.observability.logger") as mock_logger:
            record_llm_completion(
                response=response,
                model_group="capable",
                primary_model="sap/anthropic--claude-4.6-opus",
                agent_name="supervisor",
            )
        mock_logger.info.assert_called_once()
        extra = mock_logger.info.call_args[1]["extra"]
        assert extra["model_used"] == "sap/anthropic--claude-4.6-opus"
        assert extra["was_fallback"] is False
        assert extra["agent_name"] == "supervisor"

    def test_fallback_logs_warning(self) -> None:
        response = MagicMock()
        response.model = "sap/gpt-4o"
        with patch("app.core.observability.logger") as mock_logger:
            record_llm_completion(
                response=response,
                model_group="capable",
                primary_model="sap/anthropic--claude-4.6-opus",
                agent_name="supervisor",
            )
        mock_logger.warning.assert_called_once()
        extra = mock_logger.warning.call_args[1]["extra"]
        assert extra["model_used"] == "sap/gpt-4o"
        assert extra["was_fallback"] is True
        assert extra["primary_model"] == "sap/anthropic--claude-4.6-opus"

    def test_otel_span_attributes_set(self) -> None:
        response = MagicMock()
        response.model = "sap/gpt-4o"
        with (
            patch("app.core.observability.logger"),
            patch("app.core.observability.add_span_attribute") as mock_attr,
        ):
            record_llm_completion(
                response=response,
                model_group="capable",
                primary_model="sap/anthropic--claude-4.6-opus",
                agent_name="supervisor",
            )
        calls = {c.args[0]: c.args[1] for c in mock_attr.call_args_list}
        assert calls["llm.model_used"] == "sap/gpt-4o"
        assert calls["llm.model_group"] == "capable"
        assert calls["llm.fallback_activated"] == "true"

    def test_no_fallback_otel_attribute(self) -> None:
        response = MagicMock()
        response.model = "sap/anthropic--claude-4.6-opus"
        with (
            patch("app.core.observability.logger"),
            patch("app.core.observability.add_span_attribute") as mock_attr,
        ):
            record_llm_completion(
                response=response,
                model_group="capable",
                primary_model="sap/anthropic--claude-4.6-opus",
                agent_name="supervisor",
            )
        calls = {c.args[0]: c.args[1] for c in mock_attr.call_args_list}
        assert calls["llm.fallback_activated"] == "false"

    def test_response_without_model_attribute(self) -> None:
        response = MagicMock(spec=[])
        with patch("app.core.observability.logger") as mock_logger:
            record_llm_completion(
                response=response,
                model_group="capable",
                primary_model="sap/anthropic--claude-4.6-opus",
                agent_name="supervisor",
            )
        extra = mock_logger.info.call_args[1]["extra"]
        assert extra["model_used"] == "unknown"
        assert extra["was_fallback"] is False

    def test_canonical_name_does_not_trigger_fallback(self) -> None:
        response = MagicMock()
        response.model = "claude-opus-4-6"
        with patch("app.core.observability.logger") as mock_logger:
            record_llm_completion(
                response=response,
                model_group="capable",
                primary_model="sap/anthropic--claude-4.6-opus",
                agent_name="supervisor",
            )
        mock_logger.info.assert_called_once()
        extra = mock_logger.info.call_args[1]["extra"]
        assert extra["was_fallback"] is False

    def test_different_provider_model_triggers_fallback(self) -> None:
        response = MagicMock()
        response.model = "gpt-4o"
        with patch("app.core.observability.logger") as mock_logger:
            record_llm_completion(
                response=response,
                model_group="capable",
                primary_model="sap/anthropic--claude-4.6-opus",
                agent_name="supervisor",
            )
        mock_logger.warning.assert_called_once()
        extra = mock_logger.warning.call_args[1]["extra"]
        assert extra["was_fallback"] is True

    def test_different_version_triggers_fallback(self) -> None:
        response = MagicMock()
        response.model = "claude-opus-6-4"
        with patch("app.core.observability.logger") as mock_logger:
            record_llm_completion(
                response=response,
                model_group="capable",
                primary_model="sap/anthropic--claude-4.6-opus",
                agent_name="supervisor",
            )
        mock_logger.warning.assert_called_once()
        extra = mock_logger.warning.call_args[1]["extra"]
        assert extra["was_fallback"] is True


class TestRecordLlmCompletionTokenUsage:
    def test_logs_token_fields_in_extra(self) -> None:
        response = MagicMock()
        response.model = "sap/anthropic--claude-4.6-opus"
        response.usage.prompt_tokens = 100
        response.usage.completion_tokens = 50
        response.usage.total_tokens = 150
        response.usage.prompt_tokens_details = None
        response.usage.cache_read_input_tokens = 80
        response.usage.cache_creation_input_tokens = 0
        with (
            patch("app.core.observability.logger") as mock_logger,
            patch("app.core.token_usage._safe_completion_cost", return_value=0.005),
            patch("app.core.token_usage.record_token_usage"),
        ):
            record_llm_completion(
                response=response,
                model_group="capable",
                primary_model="sap/anthropic--claude-4.6-opus",
                agent_name="supervisor",
            )
        extra = mock_logger.info.call_args[1]["extra"]
        assert extra["prompt_tokens"] == 100
        assert extra["completion_tokens"] == 50
        assert extra["total_tokens"] == 150
        assert extra["cache_read_tokens"] == 80
        assert extra["cache_creation_tokens"] == 0
        assert "cost_usd" in extra

    def test_sets_otel_token_attributes(self) -> None:
        response = MagicMock()
        response.model = "sap/anthropic--claude-4.6-opus"
        response.usage.prompt_tokens = 200
        response.usage.completion_tokens = 80
        response.usage.total_tokens = 280
        response.usage.prompt_tokens_details = None
        response.usage.cache_read_input_tokens = 150
        response.usage.cache_creation_input_tokens = 20
        with (
            patch("app.core.observability.logger"),
            patch("app.core.observability.add_span_attribute") as mock_attr,
            patch("app.core.token_usage._safe_completion_cost", return_value=0.0),
            patch("app.core.token_usage.record_token_usage"),
        ):
            record_llm_completion(
                response=response,
                model_group="capable",
                primary_model="sap/anthropic--claude-4.6-opus",
                agent_name="supervisor",
            )
        calls = {c.args[0]: c.args[1] for c in mock_attr.call_args_list}
        assert calls["gen_ai.usage.input_tokens"] == "200"
        assert calls["gen_ai.usage.output_tokens"] == "80"
        assert calls["gen_ai.usage.cache_read_tokens"] == "150"
        assert calls["gen_ai.usage.cache_creation_tokens"] == "20"

    def test_calls_record_token_usage(self) -> None:
        response = MagicMock()
        response.model = "sap/anthropic--claude-4.6-opus"
        response.usage.prompt_tokens = 100
        response.usage.completion_tokens = 50
        response.usage.total_tokens = 150
        response.usage.prompt_tokens_details = None
        response.usage.cache_read_input_tokens = None
        response.usage.cache_creation_input_tokens = None
        with (
            patch("app.core.observability.logger"),
            patch("app.core.observability.add_span_attribute"),
            patch("app.core.token_usage._safe_completion_cost", return_value=0.0),
            patch("app.core.token_usage.record_token_usage") as mock_record,
        ):
            record_llm_completion(
                response=response,
                model_group="capable",
                primary_model="sap/anthropic--claude-4.6-opus",
                agent_name="supervisor",
            )
        mock_record.assert_called_once()
        usage_arg = mock_record.call_args[0][0]
        assert usage_arg.prompt_tokens == 100
        assert usage_arg.completion_tokens == 50

    def test_token_fields_in_fallback_warning(self) -> None:
        response = MagicMock()
        response.model = "sap/gpt-4o"
        response.usage.prompt_tokens = 300
        response.usage.completion_tokens = 100
        response.usage.total_tokens = 400
        response.usage.prompt_tokens_details = None
        response.usage.cache_read_input_tokens = None
        response.usage.cache_creation_input_tokens = None
        with (
            patch("app.core.observability.logger") as mock_logger,
            patch("app.core.observability.add_span_attribute"),
            patch("app.core.token_usage._safe_completion_cost", return_value=0.0),
            patch("app.core.token_usage.record_token_usage"),
        ):
            record_llm_completion(
                response=response,
                model_group="capable",
                primary_model="sap/anthropic--claude-4.6-opus",
                agent_name="supervisor",
            )
        extra = mock_logger.warning.call_args[1]["extra"]
        assert extra["prompt_tokens"] == 300
        assert extra["completion_tokens"] == 100
        assert extra["total_tokens"] == 400


class TestOnLlmSuccessTokenUsage:
    def test_logs_token_fields_in_extra(self) -> None:
        kwargs: dict[str, object] = {
            "model": "sap/anthropic--claude-4.6-sonnet",
            "litellm_params": {"model": "sap/anthropic--claude-4.6-sonnet"},
        }
        response = MagicMock()
        response.usage.prompt_tokens = 500
        response.usage.completion_tokens = 200
        response.usage.total_tokens = 700
        response.usage.prompt_tokens_details = None
        response.usage.cache_read_input_tokens = 300
        response.usage.cache_creation_input_tokens = 0
        with (
            patch("app.core.observability.logger") as mock_logger,
            patch("app.core.token_usage._safe_completion_cost", return_value=0.01),
        ):
            on_llm_success(kwargs, response)
        extra = mock_logger.info.call_args[1]["extra"]
        assert extra["prompt_tokens"] == 500
        assert extra["completion_tokens"] == 200
        assert extra["total_tokens"] == 700
        assert extra["cache_read_tokens"] == 300


class TestOnLlmSuccess:
    def test_logs_primary_model_used(self, caplog: pytest.LogCaptureFixture) -> None:
        kwargs = {
            "model": "sap/anthropic--claude-4.6-sonnet",
            "litellm_params": {"model": "sap/anthropic--claude-4.6-sonnet"},
        }
        response = MagicMock()
        with caplog.at_level("INFO"):
            on_llm_success(kwargs, response)
        assert any("llm.call.completed" in r.message for r in caplog.records)

    def test_detects_no_fallback(self) -> None:
        kwargs = {
            "model": "sap/anthropic--claude-4.6-sonnet",
            "litellm_params": {"model": "sap/anthropic--claude-4.6-sonnet"},
        }
        response = MagicMock()
        with patch("app.core.observability.logger") as mock_logger:
            on_llm_success(kwargs, response)
        log_extra = mock_logger.info.call_args[1]["extra"]
        assert log_extra["was_fallback"] is False

    def test_detects_fallback_activated(self) -> None:
        kwargs = {
            "model": "sap/openai--gpt-4o",
            "litellm_params": {"model": "sap/anthropic--claude-4.6-sonnet"},
        }
        response = MagicMock()
        with patch("app.core.observability.logger") as mock_logger:
            on_llm_success(kwargs, response)
        log_extra = mock_logger.warning.call_args[1]["extra"]
        assert log_extra["was_fallback"] is True
        assert log_extra["model_requested"] == "sap/anthropic--claude-4.6-sonnet"
        assert log_extra["model_used"] == "sap/openai--gpt-4o"

    def test_fallback_logged_as_warning(self) -> None:
        kwargs = {
            "model": "sap/openai--gpt-4o",
            "litellm_params": {"model": "sap/anthropic--claude-4.6-sonnet"},
        }
        response = MagicMock()
        with patch("app.core.observability.logger") as mock_logger:
            on_llm_success(kwargs, response)
        mock_logger.warning.assert_called_once()


class TestOnLlmFailure:
    def test_logs_failure(self) -> None:
        kwargs = {
            "model": "sap/anthropic--claude-4.6-sonnet",
            "litellm_params": {"model": "sap/anthropic--claude-4.6-sonnet"},
        }
        exc = ConnectionError("timeout")
        with patch("app.core.observability.logger") as mock_logger:
            on_llm_failure(kwargs, exc)
        mock_logger.error.assert_called_once()
        log_extra = mock_logger.error.call_args[1]["extra"]
        assert log_extra["model"] == "sap/anthropic--claude-4.6-sonnet"
        assert "timeout" in log_extra["error"]


class TestRegisterFallbackCallbacks:
    def test_appends_to_litellm_callbacks(self) -> None:
        import litellm

        original_success = litellm.success_callback[:]
        original_failure = litellm.failure_callback[:]
        try:
            litellm.success_callback = []
            litellm.failure_callback = []
            register_fallback_callbacks()
            assert on_llm_success in litellm.success_callback
            assert on_llm_failure in litellm.failure_callback
        finally:
            litellm.success_callback = original_success
            litellm.failure_callback = original_failure

    def test_idempotent_registration(self) -> None:
        import litellm

        original_success = litellm.success_callback[:]
        original_failure = litellm.failure_callback[:]
        try:
            litellm.success_callback = []
            litellm.failure_callback = []
            register_fallback_callbacks()
            register_fallback_callbacks()
            assert litellm.success_callback.count(on_llm_success) == 1
        finally:
            litellm.success_callback = original_success
            litellm.failure_callback = original_failure
