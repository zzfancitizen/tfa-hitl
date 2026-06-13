from __future__ import annotations

import unittest

from app.core.observability import record_llm_completion


class _Usage:
    def __init__(self, prompt: int, completion: int) -> None:
        self.prompt_tokens = prompt
        self.completion_tokens = completion
        self.total_tokens = prompt + completion


class _Response:
    def __init__(self, model: str, prompt: int = 100, completion: int = 50) -> None:
        self.model = model
        self.usage = _Usage(prompt, completion)


class TestFallbackDetectionWithinTier(unittest.TestCase):
    """LiteLLM Router with multiple deployments per tier shuffles between them.

    A normal in-tier shuffle is NOT a fallback: opus->sonnet within the
    'capable' tier is the router selecting from the configured pool, not
    a failover after the primary failed. We must only warn when the
    served model is OUTSIDE the requested tier.
    """

    def test_in_tier_alternative_is_not_fallback(self) -> None:
        response = _Response(model="sap/anthropic--claude-4.6-sonnet")
        with self.assertLogs("app.core.observability", level="INFO") as cm:
            record_llm_completion(
                response=response,
                model_group="capable",
                primary_model="sap/anthropic--claude-4.6-opus",
                agent_name="changer",
                tier_models=frozenset(
                    {
                        "sap/anthropic--claude-4.6-opus",
                        "sap/anthropic--claude-4.6-sonnet",
                    }
                ),
            )
        warnings = [m for m in cm.output if "llm.fallback.activated" in m]
        self.assertEqual(warnings, [])
        infos = [m for m in cm.output if "llm.call.completed" in m]
        self.assertTrue(infos, "expected llm.call.completed info log")

    def test_out_of_tier_model_is_fallback(self) -> None:
        response = _Response(model="sap/anthropic--claude-4.6-sonnet")
        with self.assertLogs("app.core.observability", level="WARNING") as cm:
            record_llm_completion(
                response=response,
                model_group="capable",
                primary_model="sap/anthropic--claude-4.6-opus",
                agent_name="changer",
                tier_models=frozenset({"sap/anthropic--claude-4.6-opus"}),
            )
        warnings = [m for m in cm.output if "llm.fallback.activated" in m]
        self.assertTrue(warnings, "expected fallback warning when model is out of tier")

    def test_omitted_tier_models_falls_back_to_primary_compare(self) -> None:
        response = _Response(model="sap/anthropic--claude-4.6-sonnet")
        with self.assertLogs("app.core.observability", level="WARNING") as cm:
            record_llm_completion(
                response=response,
                model_group="capable",
                primary_model="sap/anthropic--claude-4.6-opus",
                agent_name="changer",
            )
        warnings = [m for m in cm.output if "llm.fallback.activated" in m]
        self.assertTrue(warnings)

    def test_primary_model_match_never_fallback(self) -> None:
        response = _Response(model="sap/anthropic--claude-4.6-opus")
        with self.assertLogs("app.core.observability", level="INFO") as cm:
            record_llm_completion(
                response=response,
                model_group="capable",
                primary_model="sap/anthropic--claude-4.6-opus",
                agent_name="supervisor",
                tier_models=frozenset({"sap/anthropic--claude-4.6-opus"}),
            )
        warnings = [m for m in cm.output if "llm.fallback.activated" in m]
        self.assertEqual(warnings, [])


if __name__ == "__main__":
    unittest.main()
