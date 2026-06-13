from __future__ import annotations

import os
import unittest
from unittest import mock


class ConfigureDynatraceExporterTests(unittest.TestCase):
    """Fix 1+2: Dynatrace exporter must attach to the active TracerProvider
    (set by auto_instrument()) instead of installing a new one. The hardcoded
    'collections-email-outreach' service name must not appear."""

    def test_returns_false_when_dynatrace_url_missing(self) -> None:
        from app.main import configure_dynatrace_exporter

        env = {k: v for k, v in os.environ.items() if k != "DYNATRACE_URL"}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertFalse(configure_dynatrace_exporter())

    def test_attaches_batch_processor_to_active_sdk_tracer_provider(self) -> None:
        from opentelemetry import trace
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        from app.main import configure_dynatrace_exporter

        provider = TracerProvider()
        with mock.patch.object(trace, "get_tracer_provider", return_value=provider):
            with mock.patch.object(
                provider, "add_span_processor", wraps=provider.add_span_processor
            ) as add_proc:
                with mock.patch.dict(
                    os.environ,
                    {
                        "DYNATRACE_URL": "https://example.dynatrace.com",
                        "DYNATRACE_API_TOKEN": "abc123",
                        "DYNATRACE_EXPORTER_ENABLED": "true",
                    },
                ):
                    result = configure_dynatrace_exporter()

        self.assertTrue(result)
        self.assertEqual(add_proc.call_count, 1)
        added = add_proc.call_args.args[0]
        self.assertIsInstance(added, BatchSpanProcessor)

    def test_returns_false_when_active_provider_is_not_sdk_tracer_provider(
        self,
    ) -> None:
        from opentelemetry import trace

        from app.main import configure_dynatrace_exporter

        class NotAnSdkProvider:
            pass

        with mock.patch.object(
            trace, "get_tracer_provider", return_value=NotAnSdkProvider()
        ):
            with mock.patch.dict(
                os.environ,
                {
                    "DYNATRACE_URL": "https://example.dynatrace.com",
                    "DYNATRACE_API_TOKEN": "abc123",
                    "DYNATRACE_EXPORTER_ENABLED": "true",
                },
            ):
                with self.assertLogs("startup", level="WARNING") as logs:
                    result = configure_dynatrace_exporter()

        self.assertFalse(result)
        self.assertTrue(
            any(
                "NotAnSdkProvider" in msg or "cannot be attached" in msg
                for msg in logs.output
            )
        )

    def test_returns_false_when_url_set_but_token_missing(self) -> None:
        from opentelemetry import trace
        from opentelemetry.sdk.trace import TracerProvider

        from app.main import configure_dynatrace_exporter

        provider = TracerProvider()
        env = {k: v for k, v in os.environ.items() if k != "DYNATRACE_API_TOKEN"}
        env["DYNATRACE_URL"] = "https://example.dynatrace.com"
        env["DYNATRACE_EXPORTER_ENABLED"] = "true"

        with mock.patch.object(trace, "get_tracer_provider", return_value=provider):
            with mock.patch.object(
                provider, "add_span_processor", wraps=provider.add_span_processor
            ) as add_proc:
                with mock.patch.dict(os.environ, env, clear=True):
                    with self.assertLogs("startup", level="ERROR") as logs:
                        result = configure_dynatrace_exporter()

        self.assertFalse(result)
        self.assertEqual(add_proc.call_count, 0)
        self.assertTrue(any("DYNATRACE_API_TOKEN" in msg for msg in logs.output))


class DynatraceExporterGatingTests(unittest.TestCase):
    """Step 2A.3: DYNATRACE_URL alone must NOT activate the exporter.
    The exporter is gated by DYNATRACE_EXPORTER_ENABLED to prevent leaked
    env vars from sending traces to the wrong tenant and producing 415s."""

    def test_returns_false_when_url_and_token_set_but_gating_flag_unset(self) -> None:
        from app.main import configure_dynatrace_exporter

        env = {
            k: v
            for k, v in os.environ.items()
            if k not in {"DYNATRACE_EXPORTER_ENABLED"}
        }
        env["DYNATRACE_URL"] = "https://example.dynatrace.com"
        env["DYNATRACE_API_TOKEN"] = "abc123"

        with mock.patch.dict(os.environ, env, clear=True):
            self.assertFalse(configure_dynatrace_exporter())

    def test_returns_false_when_gating_flag_is_false(self) -> None:
        from app.main import configure_dynatrace_exporter

        with mock.patch.dict(
            os.environ,
            {
                "DYNATRACE_URL": "https://example.dynatrace.com",
                "DYNATRACE_API_TOKEN": "abc123",
                "DYNATRACE_EXPORTER_ENABLED": "false",
            },
            clear=True,
        ):
            self.assertFalse(configure_dynatrace_exporter())


class DynatraceExporterEndpointTests(unittest.TestCase):
    """Step 2A.1: URL sanitization must produce a single canonical
    /api/v2/otlp/v1/traces suffix regardless of whether DYNATRACE_URL
    is bare, ends with /api/v2/otlp, or already ends with /v1/traces.
    Step 2A.2: explicit Content-Type header must be set."""

    def _build_and_capture_exporter(self, dynatrace_url: str):
        from opentelemetry import trace
        from opentelemetry.sdk.trace import TracerProvider

        from app.main import configure_dynatrace_exporter

        provider = TracerProvider()
        with mock.patch.object(trace, "get_tracer_provider", return_value=provider):
            with mock.patch.dict(
                os.environ,
                {
                    "DYNATRACE_URL": dynatrace_url,
                    "DYNATRACE_API_TOKEN": "abc123",
                    "DYNATRACE_EXPORTER_ENABLED": "true",
                },
                clear=True,
            ):
                self.assertTrue(configure_dynatrace_exporter())

        processors = list(provider._active_span_processor._span_processors)  # type: ignore[attr-defined]
        self.assertTrue(processors, "expected at least one span processor")
        last = processors[-1]
        return last.span_exporter  # BatchSpanProcessor exposes span_exporter

    def test_bare_host_gets_canonical_path_appended(self) -> None:
        exporter = self._build_and_capture_exporter("https://example.dynatrace.com")
        self.assertEqual(
            exporter._endpoint,
            "https://example.dynatrace.com/api/v2/otlp/v1/traces",
        )

    def test_url_with_existing_otlp_suffix_is_not_duplicated(self) -> None:
        exporter = self._build_and_capture_exporter(
            "https://example.dynatrace.com/api/v2/otlp"
        )
        self.assertEqual(
            exporter._endpoint,
            "https://example.dynatrace.com/api/v2/otlp/v1/traces",
        )

    def test_url_with_full_traces_path_is_not_duplicated(self) -> None:
        exporter = self._build_and_capture_exporter(
            "https://example.dynatrace.com/api/v2/otlp/v1/traces"
        )
        self.assertEqual(
            exporter._endpoint,
            "https://example.dynatrace.com/api/v2/otlp/v1/traces",
        )

    def test_url_with_trailing_slash_is_not_duplicated(self) -> None:
        exporter = self._build_and_capture_exporter(
            "https://example.dynatrace.com/api/v2/otlp/"
        )
        self.assertEqual(
            exporter._endpoint,
            "https://example.dynatrace.com/api/v2/otlp/v1/traces",
        )

    def test_explicit_content_type_header_is_set(self) -> None:
        exporter = self._build_and_capture_exporter("https://example.dynatrace.com")
        headers = {k.lower(): v for k, v in exporter._session.headers.items()}
        self.assertEqual(headers.get("content-type"), "application/x-protobuf")
        self.assertEqual(headers.get("authorization"), "Api-Token abc123")


class StartupLoggerWiringTests(unittest.TestCase):
    """Phase 13.2: the 'startup' logger must have a handler attached at
    module-import time so that all _startup_logger.* calls made during
    top-level execution (Dynatrace gating, auto_instrument result,
    appfnd_collector_endpoint) are visible in pod logs. Without this,
    Python silently drops INFO records from a handler-less logger."""

    def test_startup_logger_has_handler_after_import(self) -> None:
        import logging

        import app.main  # noqa: F401  -- import is the action under test

        startup_logger = logging.getLogger("startup")
        effective_handlers = startup_logger.handlers or logging.getLogger().handlers
        self.assertTrue(
            effective_handlers,
            "startup logger must have at least one handler attached at import time",
        )

    def test_handler_install_precedes_startup_logger_calls_in_source(self) -> None:
        """The structural invariant: the handler install block must appear
        in app/main.py BEFORE the first _startup_logger.info() call.
        Otherwise import-time log records are silently dropped."""
        import app.main

        source_path = app.main.__file__
        assert source_path is not None
        with open(source_path, "r", encoding="utf-8") as f:
            source = f.read()

        handler_install_pos = source.find("addHandler(_handler)")
        first_log_call_pos = source.find("_startup_logger.info(")
        self.assertGreater(
            handler_install_pos, -1, "addHandler(_handler) must be present"
        )
        self.assertGreater(
            first_log_call_pos, -1, "_startup_logger.info must be present"
        )
        self.assertLess(
            handler_install_pos,
            first_log_call_pos,
            "addHandler(_handler) must run BEFORE the first _startup_logger.info() "
            "call so import-time diagnostics are not silently dropped",
        )

    def test_startup_logger_uses_structured_formatter(self) -> None:
        import logging

        import app.main  # noqa: F401

        from app.logging_config import StructuredFormatter

        root_handlers = logging.getLogger().handlers
        self.assertTrue(root_handlers)
        self.assertTrue(
            any(isinstance(h.formatter, StructuredFormatter) for h in root_handlers),
            "at least one root handler must use StructuredFormatter",
        )


class MainModuleSourceTests(unittest.TestCase):
    """Source-level checks: hardcoded wrong service name must be gone."""

    def test_main_source_does_not_reference_wrong_service_name(self) -> None:
        import app.main

        source_path = app.main.__file__
        assert source_path is not None
        with open(source_path, "r", encoding="utf-8") as f:
            source = f.read()
        self.assertNotIn("collections-email-outreach", source)

    def test_auto_instrument_failure_does_not_crash_startup(self) -> None:
        """Bug B: any non-ImportError raised by auto_instrument() must be
        caught so the app continues to start with telemetry disabled."""
        import app.main

        source_path = app.main.__file__
        assert source_path is not None
        with open(source_path, "r", encoding="utf-8") as f:
            source = f.read()
        # The block guarding auto_instrument() must catch broad Exception,
        # not just ImportError. We assert the structural invariant.
        self.assertIn("auto_instrument()", source)
        self.assertIn("except Exception", source)


class LifespanMeteringValidationTests(unittest.IsolatedAsyncioTestCase):
    """Lifespan must call metering.validate_metering_env() at startup. Under
    METERING_ENFORCE_ENV=true the call raises and aborts startup; otherwise it
    warns and lets the process come up (so dev/CI work without the secrets)."""

    def setUp(self) -> None:
        import app.core.metering as metering

        metering._reset_module_state_for_tests()

    async def test_lifespan_aborts_when_metering_env_missing_and_enforced(self) -> None:
        from app.main import build_app

        env = {
            k: v
            for k, v in os.environ.items()
            if k not in ("APPFND_CLD_SYSTEM_ROLE", "SAP_METERING_ENTITY_ID")
        }
        env["METERING_ENFORCE_ENV"] = "true"
        with mock.patch.dict(os.environ, env, clear=True):
            app = build_app(host="127.0.0.1", port=0)
            lifespan = app.router.lifespan_context

            with self.assertRaises(RuntimeError) as ctx:
                async with lifespan(app):
                    pass

        message = str(ctx.exception)
        self.assertIn("APPFND_CLD_SYSTEM_ROLE", message)

    async def test_lifespan_passes_when_metering_env_set(self) -> None:
        from app.main import build_app

        with mock.patch.dict(
            os.environ,
            {
                "APPFND_CLD_SYSTEM_ROLE": "AIAG_FIN_TREA_FIN",
                "SAP_METERING_ENTITY_ID": "AI-LPR381-STEP-0006-26Q3",
                "METERING_ENFORCE_ENV": "true",
            },
            clear=True,
        ):
            app = build_app(host="127.0.0.1", port=0)
            lifespan = app.router.lifespan_context

            async with lifespan(app):
                pass

    async def test_lifespan_starts_when_env_missing_and_unenforced(self) -> None:
        from app.main import build_app

        env = {
            k: v
            for k, v in os.environ.items()
            if k
            not in (
                "APPFND_CLD_SYSTEM_ROLE",
                "SAP_METERING_ENTITY_ID",
                "METERING_ENFORCE_ENV",
            )
        }
        with mock.patch.dict(os.environ, env, clear=True):
            app = build_app(host="127.0.0.1", port=0)
            lifespan = app.router.lifespan_context

            with self.assertLogs("app.core.metering", level="WARNING") as captured:
                async with lifespan(app):
                    pass

        joined = "\n".join(captured.output)
        self.assertIn("APPFND_CLD_SYSTEM_ROLE", joined)

    async def test_lifespan_logs_critical_before_reraising_startup_failure(
        self,
    ) -> None:
        import logging

        from app.main import build_app

        env = {
            k: v
            for k, v in os.environ.items()
            if k not in ("APPFND_CLD_SYSTEM_ROLE", "SAP_METERING_ENTITY_ID")
        }
        env["METERING_ENFORCE_ENV"] = "true"
        with mock.patch.dict(os.environ, env, clear=True):
            app = build_app(host="127.0.0.1", port=0)
            lifespan = app.router.lifespan_context

            with self.assertLogs("app.main", level=logging.CRITICAL) as captured:
                with self.assertRaises(RuntimeError):
                    async with lifespan(app):
                        pass

        critical_records = [
            r for r in captured.records if r.levelno == logging.CRITICAL
        ]
        self.assertTrue(critical_records, "expected at least one CRITICAL log")
        message = critical_records[0].getMessage()
        self.assertIn("METERING", message)
        self.assertIn("APPFND_CLD_SYSTEM_ROLE", message)


if __name__ == "__main__":
    unittest.main()
