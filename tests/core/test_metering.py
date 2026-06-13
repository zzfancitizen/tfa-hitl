from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from tests.core.metering_helpers import (
    StubClaims as _StubClaims,
    TEST_SYSTEM_ROLE as _TEST_SYSTEM_ROLE,
    attrs_of as _attrs_of,
    data_points_for as _data_points_for,
    new_reader_provider as _new_reader_provider,
    patch_metering_env as _patch_metering_env,
    value_of as _value_of,
)


class TestSetupMetricsIdempotent(unittest.TestCase):
    def setUp(self) -> None:
        from opentelemetry import metrics

        reader, provider = _new_reader_provider()
        self._reader = reader
        metrics.set_meter_provider(provider)

        import app.core.metering as metering

        metering._reset_module_state_for_tests()

    def test_setup_metrics_creates_three_counters(self) -> None:
        with patch.dict("os.environ", _patch_metering_env()):
            from app.core import metering

            metering._setup_metrics()
            self.assertIsNotNone(metering._ops_counter)
            self.assertIsNotNone(metering._input_counter)
            self.assertIsNotNone(metering._output_counter)

    def test_setup_metrics_is_idempotent(self) -> None:
        with patch.dict("os.environ", _patch_metering_env()):
            from app.core import metering

            metering._setup_metrics()
            ops_first = metering._ops_counter
            metering._setup_metrics()
            self.assertIs(metering._ops_counter, ops_first)


class TestReportOperationsCount(unittest.TestCase):
    def setUp(self) -> None:
        from opentelemetry import metrics

        reader, provider = _new_reader_provider()
        self._reader = reader
        metrics.set_meter_provider(provider)
        import app.core.metering as metering

        metering._reset_module_state_for_tests()

    def test_emits_four_attrs(self) -> None:
        with patch.dict("os.environ", _patch_metering_env()):
            from app.core.metering import report_operations_count

            report_operations_count(
                claims=_StubClaims("tenant-abc"), value=3, origin="JOULE_CLIENT"
            )

        points = _data_points_for(self._reader, "sap.metering.gen_ai.operations_count")
        self.assertEqual(len(points), 1)
        attrs = _attrs_of(points[0])
        self.assertEqual(attrs["sap.tenancy.tenant_id"], "tenant-abc")
        self.assertEqual(attrs["sap.ai.agent.trigger.type"], "JOULE_CLIENT")
        self.assertEqual(attrs["sap.cld.system_role"], _TEST_SYSTEM_ROLE)
        self.assertEqual(attrs["sap.metering.entity.id"], "AI-LPR999-STEP-0101-26Q1")
        self.assertNotIn("gen_ai.provider.name", attrs)
        self.assertNotIn("gen_ai.request.model", attrs)
        self.assertEqual(_value_of(points[0]), 3)

    def test_unknown_when_claims_none(self) -> None:
        with patch.dict("os.environ", _patch_metering_env()):
            from app.core.metering import report_operations_count

            report_operations_count(claims=None, value=1, origin="unknown")

        points = _data_points_for(self._reader, "sap.metering.gen_ai.operations_count")
        attrs = _attrs_of(points[0])
        self.assertEqual(attrs["sap.tenancy.tenant_id"], "unknown")
        self.assertEqual(attrs["sap.ai.agent.trigger.type"], "unknown")

    def test_emits_env_system_role_not_constant(self) -> None:
        with patch.dict(
            "os.environ",
            {
                "APPFND_CLD_SYSTEM_ROLE": "TEST_ROLE_SENTINEL",
                "SAP_METERING_ENTITY_ID": "AI-LPR999-STEP-0101-26Q1",
            },
            clear=True,
        ):
            from app.core.metering import report_operations_count

            report_operations_count(
                claims=_StubClaims("tenant-abc"), value=1, origin="JOULE_CLIENT"
            )

        points = _data_points_for(self._reader, "sap.metering.gen_ai.operations_count")
        attrs = _attrs_of(points[0])
        self.assertEqual(attrs["sap.cld.system_role"], "TEST_ROLE_SENTINEL")


class TestReportTokenUsage(unittest.TestCase):
    def setUp(self) -> None:
        from opentelemetry import metrics

        reader, provider = _new_reader_provider()
        self._reader = reader
        metrics.set_meter_provider(provider)
        import app.core.metering as metering

        metering._reset_module_state_for_tests()

    def test_emits_six_attrs_on_both_token_counters(self) -> None:
        with patch.dict("os.environ", _patch_metering_env()):
            from app.core.metering import report_token_usage

            report_token_usage(
                claims=_StubClaims("tenant-abc"),
                model="sap/anthropic--claude-4.6-opus",
                provider="sap",
                origin="JOULE_CLIENT",
                input_tokens=10,
                output_tokens=20,
            )

        in_points = _data_points_for(
            self._reader, "sap.metering.gen_ai.total_input_tokens_count"
        )
        out_points = _data_points_for(
            self._reader, "sap.metering.gen_ai.total_output_tokens_count"
        )
        self.assertEqual(len(in_points), 1)
        self.assertEqual(len(out_points), 1)
        self.assertEqual(_value_of(in_points[0]), 10)
        self.assertEqual(_value_of(out_points[0]), 20)
        for point in (in_points[0], out_points[0]):
            attrs = _attrs_of(point)
            self.assertEqual(attrs["sap.tenancy.tenant_id"], "tenant-abc")
            self.assertEqual(attrs["sap.ai.agent.trigger.type"], "JOULE_CLIENT")
            self.assertEqual(attrs["sap.cld.system_role"], _TEST_SYSTEM_ROLE)
            self.assertEqual(
                attrs["sap.metering.entity.id"], "AI-LPR999-STEP-0101-26Q1"
            )
            self.assertEqual(attrs["gen_ai.provider.name"], "sap")
            self.assertEqual(
                attrs["gen_ai.request.model"], "sap/anthropic--claude-4.6-opus"
            )

    def test_zero_token_values_skipped(self) -> None:
        with patch.dict("os.environ", _patch_metering_env()):
            from app.core.metering import report_token_usage

            report_token_usage(
                claims=_StubClaims(),
                model="m",
                provider="p",
                origin="JOULE_CLIENT",
                input_tokens=0,
                output_tokens=5,
            )

        self.assertEqual(
            len(
                _data_points_for(
                    self._reader, "sap.metering.gen_ai.total_input_tokens_count"
                )
            ),
            0,
        )
        self.assertEqual(
            len(
                _data_points_for(
                    self._reader, "sap.metering.gen_ai.total_output_tokens_count"
                )
            ),
            1,
        )


class TestExtractProvider(unittest.TestCase):
    """Review T1: extract_provider_from_model in metering.py and
    _extract_provider in router.py both populate the SAME OTel attribute name
    (gen_ai.provider.name) on different surfaces (counter vs span). They MUST
    agree on every input or downstream cost-attribution joins silently miss
    or double-count tokens. The metering helper now delegates to the router's
    canonical implementation.
    """

    def test_with_slash(self) -> None:
        from app.core.metering import extract_provider_from_model

        # Router contract: substring match recognises the actual provider name
        # ("anthropic"), not the prefix ("sap"). Production default model is
        # "sap/anthropic--claude-4.6-opus" — the divergent case fixed by T1.
        self.assertEqual(
            extract_provider_from_model("sap/anthropic--claude-4.6-opus"),
            "anthropic",
        )

    def test_without_slash(self) -> None:
        from app.core.metering import extract_provider_from_model

        self.assertEqual(extract_provider_from_model("just-a-name"), "sap-aicore")

    def test_empty(self) -> None:
        from app.core.metering import extract_provider_from_model

        self.assertEqual(extract_provider_from_model(""), "sap-aicore")


class TestProviderExtractionConsistency(unittest.TestCase):
    """Review T1: cross-helper consistency. Both helpers MUST return the same
    provider for the same model — they tag the same OTel attribute name on
    different surfaces."""

    def test_metering_and_router_agree_on_production_default(self) -> None:
        from app.core.metering import extract_provider_from_model
        from app.providers.llm.router import _extract_provider

        production_default = "sap/anthropic--claude-4.6-opus"
        self.assertEqual(
            extract_provider_from_model(production_default),
            _extract_provider(production_default),
        )

    def test_metering_and_router_agree_on_representative_models(self) -> None:
        from app.core.metering import extract_provider_from_model
        from app.providers.llm.router import _extract_provider

        for model in (
            "sap/anthropic--claude-4.6-opus",
            "sap/anthropic--claude-4.5-haiku",
            "anthropic--claude-sonnet-4",
            "openai--gpt-4o-mini",
            "google--gemini-2.0-flash",
            "claude-3-5-sonnet",
            "gpt-4o",
            "gemini-1.5-pro",
            "unknown-model-xyz",
            "",
        ):
            with self.subTest(model=model):
                self.assertEqual(
                    extract_provider_from_model(model),
                    _extract_provider(model),
                    f"counter and span will disagree on {model!r}",
                )


class TestMeteringContext(unittest.TestCase):
    def setUp(self) -> None:
        import app.core.metering as metering

        metering._reset_module_state_for_tests()

    def test_set_get_reset_round_trip(self) -> None:
        from app.core.metering import (
            get_metering_context,
            reset_metering_context,
            set_metering_context,
        )

        claims = _StubClaims("t-1")
        set_metering_context(claims=claims, origin="JOULE_CLIENT")
        ctx = get_metering_context()
        self.assertIs(ctx.claims, claims)
        self.assertEqual(ctx.origin, "JOULE_CLIENT")
        reset_metering_context()
        ctx2 = get_metering_context()
        self.assertIsNone(ctx2.claims)
        self.assertEqual(ctx2.origin, "unknown")

    def test_default_origin_unknown(self) -> None:
        from app.core.metering import get_metering_context

        ctx = get_metering_context()
        self.assertEqual(ctx.origin, "unknown")
        self.assertIsNone(ctx.claims)


class TestStepCounterMeteredTypes(unittest.TestCase):
    def setUp(self) -> None:
        import app.core.metering as metering

        metering._reset_module_state_for_tests()

    def test_intent_classification_is_audit_only_zero_actions(self) -> None:
        from app.core.metering import get_step_counter, reset_step_counter

        reset_step_counter()
        sc = get_step_counter()
        sc.record_intent_classification()
        self.assertEqual(sc.get_total_actions(), 0)
        breakdown = sc.get_step_breakdown()
        self.assertEqual(breakdown["intent_classification"], 1)

    def test_plan_generation_is_one_action(self) -> None:
        from app.core.metering import get_step_counter, reset_step_counter

        reset_step_counter()
        sc = get_step_counter()
        sc.record_plan_generation()
        self.assertEqual(sc.get_total_actions(), 1)

    def test_tool_call_default_one_action(self) -> None:
        from app.core.metering import get_step_counter, reset_step_counter

        reset_step_counter()
        sc = get_step_counter()
        sc.record_tool_call("get_payment", "Executed get_payment")
        self.assertEqual(sc.get_total_actions(), 1)

    def test_internal_llm_call_one_action(self) -> None:
        from app.core.metering import get_step_counter, reset_step_counter

        reset_step_counter()
        sc = get_step_counter()
        sc.record_internal_llm_call("translator", "translation helper")
        self.assertEqual(sc.get_total_actions(), 1)

    def test_format_response_one_action(self) -> None:
        from app.core.metering import get_step_counter, reset_step_counter

        reset_step_counter()
        sc = get_step_counter()
        sc.record_format_response()
        self.assertEqual(sc.get_total_actions(), 1)

    def test_total_actions_n_plus_2_for_n_tool_calls(self) -> None:
        from app.core.metering import get_step_counter, reset_step_counter

        reset_step_counter()
        sc = get_step_counter()
        sc.record_intent_classification()
        sc.record_plan_generation()
        sc.record_tool_call("a")
        sc.record_tool_call("b")
        sc.record_tool_call("c")
        sc.record_format_response()
        self.assertEqual(sc.get_total_actions(), 5)

    def test_duplicate_intent_plan_format_skipped(self) -> None:
        from app.core.metering import get_step_counter, reset_step_counter

        reset_step_counter()
        sc = get_step_counter()
        sc.record_intent_classification()
        sc.record_intent_classification()
        sc.record_plan_generation()
        sc.record_plan_generation()
        sc.record_format_response()
        sc.record_format_response()
        breakdown = sc.get_step_breakdown()
        self.assertEqual(breakdown["intent_classification"], 1)
        self.assertEqual(breakdown["plan_generation"], 1)
        self.assertEqual(breakdown["format_response"], 1)
        self.assertEqual(sc.get_total_actions(), 2)


class TestStepCounterZeroStepAudit(unittest.TestCase):
    def setUp(self) -> None:
        import app.core.metering as metering

        metering._reset_module_state_for_tests()

    def test_retry_recorded_in_audit_only(self) -> None:
        from app.core.metering import get_step_counter, reset_step_counter

        reset_step_counter()
        sc = get_step_counter()
        sc.record_tool_call("get_payment")
        sc.record_retry_attempt("get_payment", attempt=1, reason="timeout")
        sc.record_retry_attempt("get_payment", attempt=2, reason="timeout")
        self.assertEqual(sc.get_total_actions(), 1)
        self.assertEqual(len(sc.get_zero_step_operations()), 2)

    def test_retry_bumps_iteration_count_on_matching_tool_only(self) -> None:
        from app.core.metering import get_step_counter, reset_step_counter

        reset_step_counter()
        sc = get_step_counter()
        sc.record_tool_call("tool_a")
        sc.record_tool_call("tool_b")
        sc.record_retry_attempt("tool_a", attempt=1, reason="timeout")

        steps = sc.get_steps()
        tool_a_steps = [s for s in steps if s.tool_name == "tool_a"]
        tool_b_steps = [s for s in steps if s.tool_name == "tool_b"]
        self.assertEqual(len(tool_a_steps), 1)
        self.assertEqual(len(tool_b_steps), 1)
        self.assertEqual(tool_a_steps[0].iteration_count, 2)
        self.assertEqual(tool_b_steps[0].iteration_count, 1)

    def test_technical_error_not_metered(self) -> None:
        from app.core.metering import get_step_counter, reset_step_counter

        reset_step_counter()
        sc = get_step_counter()
        sc.record_technical_error("tool_exec_error", "boom")
        self.assertEqual(sc.get_total_actions(), 0)
        self.assertEqual(len(sc.get_zero_step_operations()), 1)

    def test_deterministic_api_call_not_metered(self) -> None:
        from app.core.metering import get_step_counter, reset_step_counter

        reset_step_counter()
        sc = get_step_counter()
        sc.record_deterministic_api_call("fetch_config", "config lookup")
        self.assertEqual(sc.get_total_actions(), 0)


class TestStepCostsByToolRegistry(unittest.TestCase):
    def setUp(self) -> None:
        import app.core.metering as metering

        metering._reset_module_state_for_tests()

    def test_default_cost_one(self) -> None:
        from app.core.metering import get_step_counter, reset_step_counter

        reset_step_counter()
        sc = get_step_counter()
        sc.record_tool_call("ordinary_tool")
        self.assertEqual(sc.get_total_actions(), 1)

    def test_high_value_tool_int_cost(self) -> None:
        from app.core import metering

        metering._reset_module_state_for_tests()
        metering.STEP_COSTS_BY_TOOL["expensive_tool"] = 3
        try:
            sc = metering.get_step_counter()
            sc.record_tool_call("expensive_tool")
            self.assertEqual(sc.get_total_actions(), 3)
        finally:
            metering.STEP_COSTS_BY_TOOL.clear()


class TestReportStepCount(unittest.TestCase):
    def setUp(self) -> None:
        from opentelemetry import metrics

        reader, provider = _new_reader_provider()
        self._reader = reader
        metrics.set_meter_provider(provider)

        import app.core.metering as metering

        metering._reset_module_state_for_tests()

    def test_flushes_total_actions(self) -> None:
        with patch.dict("os.environ", _patch_metering_env()):
            from app.core.metering import (
                get_step_counter,
                report_step_count,
                reset_step_counter,
            )

            reset_step_counter()
            sc = get_step_counter()
            sc.record_intent_classification()
            sc.record_plan_generation()
            sc.record_tool_call("a")
            sc.record_format_response()
            report_step_count(claims=_StubClaims("t-x"), origin="JOULE_CLIENT")

        points = _data_points_for(self._reader, "sap.metering.gen_ai.operations_count")
        self.assertEqual(len(points), 1)
        self.assertEqual(_value_of(points[0]), 3)

    def test_zero_total_falls_back_to_one(self) -> None:
        with patch.dict("os.environ", _patch_metering_env()):
            from app.core.metering import report_step_count, reset_step_counter

            reset_step_counter()
            report_step_count(claims=_StubClaims("t-x"), origin="JOULE_CLIENT")

        points = _data_points_for(self._reader, "sap.metering.gen_ai.operations_count")
        self.assertEqual(len(points), 1)
        self.assertEqual(_value_of(points[0]), 1)


class TestEnvFallbackBehaviour(unittest.TestCase):
    def setUp(self) -> None:
        from opentelemetry import metrics

        reader, provider = _new_reader_provider()
        self._reader = reader
        metrics.set_meter_provider(provider)
        import app.core.metering as metering

        metering._reset_module_state_for_tests()

    def test_skips_emission_when_env_unset(self) -> None:
        with patch.dict("os.environ", {}, clear=False):
            for k in ("APPFND_CLD_SYSTEM_ROLE", "SAP_METERING_ENTITY_ID"):
                if k in os.environ:
                    del os.environ[k]
            from app.core.metering import report_operations_count

            report_operations_count(
                claims=_StubClaims(), value=2, origin="JOULE_CLIENT"
            )

        self.assertEqual(
            len(_data_points_for(self._reader, "sap.metering.gen_ai.operations_count")),
            0,
        )


class TestResetStepCounter(unittest.TestCase):
    def setUp(self) -> None:
        import app.core.metering as metering

        metering._reset_module_state_for_tests()

    def test_clears_steps_and_audit(self) -> None:
        from app.core.metering import get_step_counter, reset_step_counter

        reset_step_counter()
        sc = get_step_counter()
        sc.record_plan_generation()
        sc.record_tool_call("t")
        sc.record_retry_attempt("t", 1, "x")
        reset_step_counter()
        sc2 = get_step_counter()
        self.assertEqual(sc2.get_total_actions(), 0)
        self.assertEqual(len(sc2.get_zero_step_operations()), 0)

    def test_safe_when_already_clean(self) -> None:
        from app.core.metering import reset_step_counter

        reset_step_counter()
        reset_step_counter()


class TestValidateMeteringEnv(unittest.TestCase):
    def setUp(self) -> None:
        import app.core.metering as metering

        metering._reset_module_state_for_tests()

    def test_passes_when_both_set(self) -> None:
        from app.core.metering import validate_metering_env

        with patch.dict(
            "os.environ",
            {
                "APPFND_CLD_SYSTEM_ROLE": "AIAG_FIN_TREA_FIN",
                "SAP_METERING_ENTITY_ID": "AI-LPR381-STEP-0006-26Q3",
            },
        ):
            validate_metering_env()

    def test_raises_when_system_role_unset_and_enforced(self) -> None:
        from app.core.metering import validate_metering_env

        env = {
            k: v for k, v in os.environ.items() if k not in ("APPFND_CLD_SYSTEM_ROLE",)
        }
        env["SAP_METERING_ENTITY_ID"] = "AI-LPR381-STEP-0006-26Q3"
        env["METERING_ENFORCE_ENV"] = "true"
        with patch.dict("os.environ", env, clear=True):
            with self.assertRaises(RuntimeError) as ctx:
                validate_metering_env()
        self.assertIn("APPFND_CLD_SYSTEM_ROLE", str(ctx.exception))

    def test_raises_when_entity_id_unset_and_enforced(self) -> None:
        from app.core.metering import validate_metering_env

        with patch.dict(
            "os.environ",
            {
                "APPFND_CLD_SYSTEM_ROLE": "AIAG_FIN_TREA_FIN",
                "METERING_ENFORCE_ENV": "true",
            },
            clear=True,
        ):
            with self.assertRaises(RuntimeError) as ctx:
                validate_metering_env()
        self.assertIn("SAP_METERING_ENTITY_ID", str(ctx.exception))

    def test_raises_when_system_role_empty_string_and_enforced(self) -> None:
        from app.core.metering import validate_metering_env

        with patch.dict(
            "os.environ",
            {
                "APPFND_CLD_SYSTEM_ROLE": "",
                "SAP_METERING_ENTITY_ID": "AI-LPR381-STEP-0006-26Q3",
                "METERING_ENFORCE_ENV": "true",
            },
            clear=True,
        ):
            with self.assertRaises(RuntimeError) as ctx:
                validate_metering_env()
        self.assertIn("APPFND_CLD_SYSTEM_ROLE", str(ctx.exception))

    def test_lists_all_missing_vars_when_enforced(self) -> None:
        from app.core.metering import validate_metering_env

        with patch.dict("os.environ", {"METERING_ENFORCE_ENV": "true"}, clear=True):
            with self.assertRaises(RuntimeError) as ctx:
                validate_metering_env()
        message = str(ctx.exception)
        self.assertIn("APPFND_CLD_SYSTEM_ROLE", message)
        self.assertIn("SAP_METERING_ENTITY_ID", message)

    def test_warns_but_does_not_raise_when_unenforced(self) -> None:
        from app.core.metering import validate_metering_env

        with patch.dict("os.environ", {}, clear=True):
            with self.assertLogs("app.core.metering", level="WARNING") as cm:
                validate_metering_env()
        joined = "\n".join(cm.output)
        self.assertIn("APPFND_CLD_SYSTEM_ROLE", joined)
        self.assertIn("SAP_METERING_ENTITY_ID", joined)

    def test_unenforced_warning_emitted_only_once(self) -> None:
        from app.core.metering import validate_metering_env

        with patch.dict("os.environ", {}, clear=True):
            with self.assertLogs("app.core.metering", level="WARNING") as cm:
                validate_metering_env()
                validate_metering_env()
        warning_lines = [line for line in cm.output if "APPFND_CLD_SYSTEM_ROLE" in line]
        self.assertEqual(len(warning_lines), 1)

    def test_enforce_flag_falsy_values_do_not_raise(self) -> None:
        from app.core.metering import validate_metering_env

        for falsy in ("false", "0", "no", ""):
            with self.subTest(value=falsy):
                with patch.dict(
                    "os.environ", {"METERING_ENFORCE_ENV": falsy}, clear=True
                ):
                    import app.core.metering as metering

                    metering._reset_module_state_for_tests()
                    with self.assertLogs("app.core.metering", level="WARNING") as cm:
                        validate_metering_env()
                joined = "\n".join(cm.output)
                self.assertIn("APPFND_CLD_SYSTEM_ROLE", joined)


if __name__ == "__main__":
    unittest.main()
