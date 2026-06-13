from __future__ import annotations

import os
import unittest
from unittest import mock


class BuildAppTypingTests(unittest.TestCase):
    """Fix 3+4: build_app should return Starlette and respect AGENT_PUBLIC_URL."""

    def test_build_app_returns_starlette_instance(self) -> None:
        from starlette.applications import Starlette

        from app.main import build_app

        app = build_app(host="127.0.0.1", port=0)

        self.assertIsInstance(app, Starlette)

    def test_build_app_uses_agent_public_url_when_set(self) -> None:
        from app.main import build_app

        with mock.patch.dict(
            os.environ, {"AGENT_PUBLIC_URL": "https://public.example.com/"}
        ):
            app = build_app(host="127.0.0.1", port=0)

        agent_card = self._extract_agent_card_url(app)
        self.assertEqual(agent_card, "https://public.example.com/")

    def test_build_app_falls_back_to_host_port_url(self) -> None:
        from app.main import build_app

        # Don't wipe the entire environment — module-level init has already
        # consumed env vars during import; clearing now would also affect any
        # env reads inside build_app. Just remove AGENT_PUBLIC_URL.
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AGENT_PUBLIC_URL", None)
            app = build_app(host="10.0.0.1", port=8123)

        agent_card = self._extract_agent_card_url(app)
        self.assertEqual(agent_card, "http://10.0.0.1:8123/")

    @staticmethod
    def _extract_agent_card_url(app: object) -> str:
        for route in getattr(app, "routes", []):
            handler = getattr(route, "endpoint", None) or getattr(route, "app", None)
            agent_card = getattr(handler, "__self__", None)
            agent_card = getattr(agent_card, "agent_card", None)
            if agent_card is not None:
                return str(agent_card.url)
        # Fall back to scanning closures for an AgentCard
        from a2a.types import AgentCard

        for route in getattr(app, "routes", []):
            for attr_name in ("endpoint", "app"):
                func = getattr(route, attr_name, None)
                closure = getattr(func, "__closure__", None) or ()
                for cell in closure:
                    contents = getattr(cell, "cell_contents", None)
                    if isinstance(contents, AgentCard):
                        return str(contents.url)
        raise AssertionError("AgentCard URL not found on built app")


if __name__ == "__main__":
    unittest.main()
