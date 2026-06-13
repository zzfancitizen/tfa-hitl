from __future__ import annotations

import logging
import unittest


class LogWraptDiagnosticsTests(unittest.TestCase):
    """The Docker startup log shows
    `Error initializing LangChain instrumentor: wrap_function_wrapper() got an
    unexpected keyword argument 'module'`, but the same pinned versions
    (wrapt 1.17.3 / opentelemetry-instrumentation-langchain 0.60.0 /
    traceloop-sdk 0.54.0) accept kwargs locally.

    To find the divergence we need a one-time startup diagnostic that records
    *which* wrapt is actually loaded inside the container: version, the
    resolved ``wrap_function_wrapper`` signature, and the source file. The
    function must run BEFORE ``auto_instrument()`` so the data is captured
    even if instrumentation later raises.
    """

    def test_emits_single_info_record_with_wrapt_version_signature_and_source(
        self,
    ) -> None:
        from app.main import _log_wrapt_diagnostics

        with self.assertLogs("startup", level="INFO") as cm:
            _log_wrapt_diagnostics()

        diagnostic_records = [
            r for r in cm.records if r.getMessage().startswith("wrapt.diagnostics")
        ]
        self.assertEqual(len(diagnostic_records), 1)

        record = diagnostic_records[0]
        self.assertTrue(hasattr(record, "wrapt_version"))
        self.assertTrue(hasattr(record, "wrap_function_wrapper_signature"))
        self.assertTrue(hasattr(record, "wrap_function_wrapper_source"))

        signature = getattr(record, "wrap_function_wrapper_signature")
        source = getattr(record, "wrap_function_wrapper_source")
        self.assertIn("module", signature)
        self.assertIn("name", signature)
        self.assertIn("wrapper", signature)
        self.assertTrue(source.endswith(".py"))

    def test_does_not_raise_when_wrapt_unavailable(self) -> None:
        from app import main as main_module

        original = main_module.wrapt  # type: ignore[attr-defined]
        main_module.wrapt = None  # type: ignore[attr-defined]
        try:
            with self.assertLogs("startup", level="INFO") as cm:
                main_module._log_wrapt_diagnostics()
            messages = [r.getMessage() for r in cm.records]
            self.assertTrue(
                any("wrapt.diagnostics.unavailable" in m for m in messages),
                msg=f"expected unavailable diagnostic; got {messages}",
            )
        finally:
            main_module.wrapt = original  # type: ignore[attr-defined]


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    unittest.main()
