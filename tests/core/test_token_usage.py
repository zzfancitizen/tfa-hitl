from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from pydantic import ValidationError

from app.core.token_usage import (
    LlmTokenUsage,
    LlmTokenUsageSummary,
    compute_usage_delta,
    extract_token_usage,
    get_request_usage_summary,
    log_request_usage_summary,
    merge_usage,
    record_token_usage,
    reset_request_usage,
    snapshot_usage,
)


class TestLlmTokenUsage:
    def test_default_values(self) -> None:
        usage = LlmTokenUsage()
        assert usage.prompt_tokens == 0
        assert usage.completion_tokens == 0
        assert usage.total_tokens == 0
        assert usage.cache_read_tokens == 0
        assert usage.cache_creation_tokens == 0
        assert usage.cost_usd == 0.0
        assert usage.model_name == ""
        assert usage.agent_name == ""

    def test_frozen(self) -> None:
        usage = LlmTokenUsage(prompt_tokens=10)
        with pytest.raises(ValidationError):
            usage.prompt_tokens = 20  # type: ignore[misc]

    def test_from_explicit_values(self) -> None:
        usage = LlmTokenUsage(
            prompt_tokens=100,
            completion_tokens=50,
            total_tokens=150,
            cache_read_tokens=80,
            cache_creation_tokens=20,
            cost_usd=0.005,
            model_name="claude-opus-4-6",
            agent_name="supervisor",
        )
        assert usage.prompt_tokens == 100
        assert usage.cost_usd == 0.005
        assert usage.model_name == "claude-opus-4-6"

    def test_extra_forbid(self) -> None:
        with pytest.raises(ValidationError):
            LlmTokenUsage(unexpected_field="value")  # type: ignore[call-arg]


class TestLlmTokenUsageSummary:
    def test_default_values(self) -> None:
        summary = LlmTokenUsageSummary()
        assert summary.llm_call_count == 0
        assert summary.total_prompt_tokens == 0
        assert summary.total_completion_tokens == 0
        assert summary.total_tokens == 0
        assert summary.total_cache_read_tokens == 0
        assert summary.total_cache_creation_tokens == 0
        assert summary.total_cost_usd == 0.0

    def test_frozen(self) -> None:
        summary = LlmTokenUsageSummary()
        with pytest.raises(ValidationError):
            summary.llm_call_count = 5  # type: ignore[misc]

    def test_extra_forbid(self) -> None:
        with pytest.raises(ValidationError):
            LlmTokenUsageSummary(extra="bad")  # type: ignore[call-arg]


class TestExtractTokenUsage:
    def test_extracts_standard_fields(self) -> None:
        response = MagicMock()
        response.usage.prompt_tokens = 100
        response.usage.completion_tokens = 50
        response.usage.total_tokens = 150
        response.usage.prompt_tokens_details = None
        response.usage.cache_read_input_tokens = None
        response.usage.cache_creation_input_tokens = None
        with patch("app.core.token_usage._safe_completion_cost", return_value=0.0):
            usage = extract_token_usage(
                response, model_name="claude", agent_name="supervisor"
            )
        assert usage.prompt_tokens == 100
        assert usage.completion_tokens == 50
        assert usage.total_tokens == 150

    def test_extracts_cache_from_prompt_tokens_details(self) -> None:
        response = MagicMock()
        response.usage.prompt_tokens = 200
        response.usage.completion_tokens = 30
        response.usage.total_tokens = 230
        details = MagicMock()
        details.cached_tokens = 150
        details.cache_creation_tokens = 50
        response.usage.prompt_tokens_details = details
        response.usage.cache_read_input_tokens = None
        response.usage.cache_creation_input_tokens = None
        with patch("app.core.token_usage._safe_completion_cost", return_value=0.0):
            usage = extract_token_usage(
                response, model_name="claude", agent_name="proposal"
            )
        assert usage.cache_read_tokens == 150
        assert usage.cache_creation_tokens == 50

    def test_extracts_cache_from_anthropic_raw_fields(self) -> None:
        response = MagicMock()
        response.usage.prompt_tokens = 200
        response.usage.completion_tokens = 30
        response.usage.total_tokens = 230
        response.usage.prompt_tokens_details = None
        response.usage.cache_read_input_tokens = 120
        response.usage.cache_creation_input_tokens = 40
        with patch("app.core.token_usage._safe_completion_cost", return_value=0.0):
            usage = extract_token_usage(
                response, model_name="claude", agent_name="changer"
            )
        assert usage.cache_read_tokens == 120
        assert usage.cache_creation_tokens == 40

    def test_anthropic_raw_fields_take_precedence_over_details(self) -> None:
        response = MagicMock()
        response.usage.prompt_tokens = 200
        response.usage.completion_tokens = 30
        response.usage.total_tokens = 230
        details = MagicMock()
        details.cached_tokens = 99
        details.cache_creation_tokens = 11
        response.usage.prompt_tokens_details = details
        response.usage.cache_read_input_tokens = 50
        response.usage.cache_creation_input_tokens = 5
        with patch("app.core.token_usage._safe_completion_cost", return_value=0.0):
            usage = extract_token_usage(
                response, model_name="claude", agent_name="supervisor"
            )
        assert usage.cache_read_tokens == 50
        assert usage.cache_creation_tokens == 5

    def test_zero_details_does_not_suppress_anthropic_raw_fields(self) -> None:
        response = MagicMock()
        response.usage.prompt_tokens = 200
        response.usage.completion_tokens = 30
        response.usage.total_tokens = 230
        details = MagicMock()
        details.cached_tokens = 0
        details.cache_creation_tokens = None
        response.usage.prompt_tokens_details = details
        response.usage.cache_read_input_tokens = 120
        response.usage.cache_creation_input_tokens = 40
        with patch("app.core.token_usage._safe_completion_cost", return_value=0.0):
            usage = extract_token_usage(
                response, model_name="claude", agent_name="proposal"
            )
        assert usage.cache_read_tokens == 120
        assert usage.cache_creation_tokens == 40

    def test_both_paths_zero_returns_zero(self) -> None:
        response = MagicMock()
        response.usage.prompt_tokens = 200
        response.usage.completion_tokens = 30
        response.usage.total_tokens = 230
        details = MagicMock()
        details.cached_tokens = 0
        details.cache_creation_tokens = 0
        response.usage.prompt_tokens_details = details
        response.usage.cache_read_input_tokens = 0
        response.usage.cache_creation_input_tokens = 0
        with patch("app.core.token_usage._safe_completion_cost", return_value=0.0):
            usage = extract_token_usage(
                response, model_name="claude", agent_name="supervisor"
            )
        assert usage.cache_read_tokens == 0
        assert usage.cache_creation_tokens == 0

    def test_graceful_degradation_no_usage(self) -> None:
        response = MagicMock(spec=[])
        usage = extract_token_usage(
            response, model_name="claude", agent_name="supervisor"
        )
        assert usage.prompt_tokens == 0
        assert usage.completion_tokens == 0
        assert usage.total_tokens == 0
        assert usage.cache_read_tokens == 0
        assert usage.cache_creation_tokens == 0

    def test_cost_estimation(self) -> None:
        response = MagicMock()
        response.usage.prompt_tokens = 100
        response.usage.completion_tokens = 50
        response.usage.total_tokens = 150
        response.usage.prompt_tokens_details = None
        response.usage.cache_read_input_tokens = None
        response.usage.cache_creation_input_tokens = None
        with patch("app.core.token_usage._safe_completion_cost", return_value=0.0042):
            usage = extract_token_usage(
                response, model_name="claude", agent_name="supervisor"
            )
        assert usage.cost_usd == 0.0042

    def test_cost_estimation_failure_defaults_to_zero(self) -> None:
        response = MagicMock()
        response.usage.prompt_tokens = 100
        response.usage.completion_tokens = 50
        response.usage.total_tokens = 150
        response.usage.prompt_tokens_details = None
        response.usage.cache_read_input_tokens = None
        response.usage.cache_creation_input_tokens = None
        with patch("app.core.token_usage._safe_completion_cost", return_value=0.0):
            usage = extract_token_usage(
                response, model_name="claude", agent_name="supervisor"
            )
        assert usage.cost_usd == 0.0

    def test_model_and_agent_name_set(self) -> None:
        response = MagicMock()
        response.usage.prompt_tokens = 10
        response.usage.completion_tokens = 5
        response.usage.total_tokens = 15
        response.usage.prompt_tokens_details = None
        response.usage.cache_read_input_tokens = None
        response.usage.cache_creation_input_tokens = None
        with patch("app.core.token_usage._safe_completion_cost", return_value=0.0):
            usage = extract_token_usage(
                response, model_name="claude-opus-4-6", agent_name="changer"
            )
        assert usage.model_name == "claude-opus-4-6"
        assert usage.agent_name == "changer"


class TestMergeUsage:
    def test_merge_adds_fields(self) -> None:
        summary = LlmTokenUsageSummary(
            llm_call_count=1,
            total_prompt_tokens=100,
            total_completion_tokens=50,
            total_tokens=150,
            total_cache_read_tokens=80,
            total_cache_creation_tokens=20,
            total_cost_usd=0.005,
        )
        usage = LlmTokenUsage(
            prompt_tokens=200,
            completion_tokens=100,
            total_tokens=300,
            cache_read_tokens=160,
            cache_creation_tokens=40,
            cost_usd=0.010,
        )
        result = merge_usage(summary, usage)
        assert result.llm_call_count == 2
        assert result.total_prompt_tokens == 300
        assert result.total_completion_tokens == 150
        assert result.total_tokens == 450
        assert result.total_cache_read_tokens == 240
        assert result.total_cache_creation_tokens == 60
        assert result.total_cost_usd == pytest.approx(0.015)

    def test_merge_returns_new_instance(self) -> None:
        summary = LlmTokenUsageSummary(llm_call_count=1, total_prompt_tokens=100)
        usage = LlmTokenUsage(prompt_tokens=50)
        result = merge_usage(summary, usage)
        assert result is not summary
        assert summary.total_prompt_tokens == 100
        assert result.total_prompt_tokens == 150

    def test_merge_from_zero(self) -> None:
        summary = LlmTokenUsageSummary()
        usage = LlmTokenUsage(prompt_tokens=50, completion_tokens=20, total_tokens=70)
        result = merge_usage(summary, usage)
        assert result.llm_call_count == 1
        assert result.total_prompt_tokens == 50


class TestContextVarAccumulator:
    def test_reset_returns_token_and_zeroes_summary(self) -> None:
        token = reset_request_usage()
        summary = get_request_usage_summary()
        assert summary.llm_call_count == 0
        assert summary.total_tokens == 0
        from app.core.token_usage import _request_usage

        _request_usage.reset(token)

    def test_record_accumulates_multiple_calls(self) -> None:
        token = reset_request_usage()
        record_token_usage(
            LlmTokenUsage(prompt_tokens=100, completion_tokens=50, total_tokens=150)
        )
        record_token_usage(
            LlmTokenUsage(prompt_tokens=200, completion_tokens=80, total_tokens=280)
        )
        summary = get_request_usage_summary()
        assert summary.llm_call_count == 2
        assert summary.total_prompt_tokens == 300
        assert summary.total_completion_tokens == 130
        assert summary.total_tokens == 430
        from app.core.token_usage import _request_usage

        _request_usage.reset(token)

    def test_snapshot_returns_current_state(self) -> None:
        token = reset_request_usage()
        record_token_usage(
            LlmTokenUsage(prompt_tokens=100, completion_tokens=50, total_tokens=150)
        )
        snap = snapshot_usage()
        assert snap.llm_call_count == 1
        assert snap.total_prompt_tokens == 100
        record_token_usage(
            LlmTokenUsage(prompt_tokens=200, completion_tokens=80, total_tokens=280)
        )
        assert snap.llm_call_count == 1
        from app.core.token_usage import _request_usage

        _request_usage.reset(token)


class TestComputeUsageDelta:
    def test_computes_difference(self) -> None:
        before = LlmTokenUsageSummary(
            llm_call_count=1,
            total_prompt_tokens=100,
            total_completion_tokens=50,
            total_tokens=150,
            total_cache_read_tokens=80,
            total_cache_creation_tokens=20,
            total_cost_usd=0.005,
        )
        after = LlmTokenUsageSummary(
            llm_call_count=3,
            total_prompt_tokens=400,
            total_completion_tokens=200,
            total_tokens=600,
            total_cache_read_tokens=300,
            total_cache_creation_tokens=60,
            total_cost_usd=0.020,
        )
        delta = compute_usage_delta(before, after)
        assert delta.llm_call_count == 2
        assert delta.total_prompt_tokens == 300
        assert delta.total_completion_tokens == 150
        assert delta.total_tokens == 450
        assert delta.total_cache_read_tokens == 220
        assert delta.total_cache_creation_tokens == 40
        assert delta.total_cost_usd == pytest.approx(0.015)

    def test_delta_from_identical_summaries_is_zero(self) -> None:
        summary = LlmTokenUsageSummary(
            llm_call_count=2, total_prompt_tokens=200, total_tokens=300
        )
        delta = compute_usage_delta(summary, summary)
        assert delta.llm_call_count == 0
        assert delta.total_prompt_tokens == 0
        assert delta.total_tokens == 0


class TestLogRequestUsageSummary:
    def test_logs_summary_when_calls_exist(self) -> None:
        token = reset_request_usage()
        record_token_usage(
            LlmTokenUsage(
                prompt_tokens=100,
                completion_tokens=50,
                total_tokens=150,
                cache_read_tokens=80,
                cost_usd=0.005,
            )
        )
        with patch("app.core.token_usage.logger") as mock_logger:
            log_request_usage_summary(agent_name="supervisor", context_id="ctx-test")
        mock_logger.info.assert_called_once()
        extra = mock_logger.info.call_args[1]["extra"]
        assert extra["agent_name"] == "supervisor"
        assert extra["context_id"] == "ctx-test"
        assert extra["llm_calls"] == 1
        assert extra["total_prompt_tokens"] == 100
        assert extra["total_cache_read_tokens"] == 80
        from app.core.token_usage import _request_usage

        _request_usage.reset(token)

    def test_skips_log_when_no_calls(self) -> None:
        token = reset_request_usage()
        with patch("app.core.token_usage.logger") as mock_logger:
            log_request_usage_summary(agent_name="supervisor", context_id="ctx-test")
        mock_logger.info.assert_not_called()
        from app.core.token_usage import _request_usage

        _request_usage.reset(token)

    def test_logs_delta_for_subagent(self) -> None:
        token = reset_request_usage()
        record_token_usage(
            LlmTokenUsage(prompt_tokens=100, completion_tokens=50, total_tokens=150)
        )
        snap = snapshot_usage()
        record_token_usage(
            LlmTokenUsage(prompt_tokens=200, completion_tokens=80, total_tokens=280)
        )
        delta = compute_usage_delta(snap, get_request_usage_summary())
        with patch("app.core.token_usage.logger") as mock_logger:
            log_request_usage_summary(
                agent_name="proposal",
                context_id="ctx-test",
                usage_override=delta,
            )
        extra = mock_logger.info.call_args[1]["extra"]
        assert extra["llm_calls"] == 1
        assert extra["total_prompt_tokens"] == 200
        from app.core.token_usage import _request_usage

        _request_usage.reset(token)
