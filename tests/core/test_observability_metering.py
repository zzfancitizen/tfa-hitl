from __future__ import annotations

import unittest
from unittest.mock import patch

from tests.core.metering_helpers import (
    StubClaims as _StubClaims,
    attrs_of as _attrs_of,
    data_points_for as _data_points_for,
    new_reader_provider as _new_reader_provider,
    patch_metering_env as _patch_env,
    value_of as _value_of,
)


class _Usage:
    def __init__(self, prompt: int, completion: int) -> None:
        self.prompt_tokens = prompt
        self.completion_tokens = completion
        self.total_tokens = prompt + completion


class _Response:
    def __init__(self, model: str, prompt: int, completion: int) -> None:
        self.model = model
        self.usage = _Usage(prompt, completion)


class TestRecordLlmCompletionMetering(unittest.TestCase):
    def setUp(self) -> None:
        from opentelemetry import metrics

        reader, provider = _new_reader_provider()
        self._reader = reader
        metrics.set_meter_provider(provider)
        import app.core.metering as metering

        metering._reset_module_state_for_tests()

    def test_emits_token_counters_with_attributes_from_context(self) -> None:
        from app.core.metering import set_metering_context
        from app.core.observability import record_llm_completion

        set_metering_context(claims=_StubClaims("tenant-abc"), origin="JOULE_CLIENT")
        with patch.dict("os.environ", _patch_env()):
            response = _Response("sap/anthropic--claude-4.6-opus", 12, 34)
            record_llm_completion(
                response=response,
                model_group="primary",
                primary_model="sap/anthropic--claude-4.6-opus",
                agent_name="supervisor",
            )

        in_pts = _data_points_for(
            self._reader, "sap.metering.gen_ai.total_input_tokens_count"
        )
        out_pts = _data_points_for(
            self._reader, "sap.metering.gen_ai.total_output_tokens_count"
        )
        self.assertEqual(len(in_pts), 1)
        self.assertEqual(len(out_pts), 1)
        self.assertEqual(_value_of(in_pts[0]), 12)
        self.assertEqual(_value_of(out_pts[0]), 34)
        attrs = _attrs_of(in_pts[0])
        self.assertEqual(attrs["sap.tenancy.tenant_id"], "tenant-abc")
        self.assertEqual(attrs["sap.ai.agent.trigger.type"], "JOULE_CLIENT")
        self.assertEqual(
            attrs["gen_ai.request.model"], "sap/anthropic--claude-4.6-opus"
        )
        # Review T1: extract_provider_from_model now delegates to the router's
        # canonical helper, which returns "anthropic" (not "sap") for the
        # production default model "sap/anthropic--claude-4.6-opus". This
        # ensures the metering counter and span attribute (both named
        # gen_ai.provider.name on different surfaces) agree on every input.
        self.assertEqual(attrs["gen_ai.provider.name"], "anthropic")


if __name__ == "__main__":
    unittest.main()
