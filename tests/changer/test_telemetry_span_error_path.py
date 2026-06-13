from __future__ import annotations

import unittest
from unittest.mock import AsyncMock, MagicMock, patch


class ChangerAgentSpanErrorTests(unittest.IsolatedAsyncioTestCase):
    async def test_run_records_business_attrs_when_ainvoke_raises(self) -> None:
        from app.changer.agent import ChangerAgent
        from app.changer.backend import StubChangerBackend

        agent = ChangerAgent(llm=MagicMock(), backend=StubChangerBackend())
        agent.graph.ainvoke = AsyncMock(side_effect=RuntimeError("boom"))

        fake_span = MagicMock()
        fake_cm = MagicMock()
        fake_cm.__enter__ = MagicMock(return_value=fake_span)
        fake_cm.__exit__ = MagicMock(return_value=False)

        with patch("app.core.observability.invoke_agent_span", return_value=fake_cm):
            with self.assertRaises(RuntimeError):
                await agent.run("hello", "ctx-fail")

        attrs: dict[str, str] = {}
        for c in fake_span.set_attribute.call_args_list:
            if len(c.args) == 2:
                attrs[c.args[0]] = c.args[1]
        self.assertEqual(attrs.get("agent.name"), "changer")
        self.assertEqual(attrs.get("response.length"), "0")
        self.assertIn("agent.call_count", attrs)
        self.assertIn("tool.call_count", attrs)


if __name__ == "__main__":
    unittest.main()
