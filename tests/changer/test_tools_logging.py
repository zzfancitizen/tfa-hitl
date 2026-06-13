from __future__ import annotations

import unittest
from unittest.mock import AsyncMock, MagicMock

from app.changer.backend import ChangerBackend
from app.changer.tools import create_fetch_instrument_details_tool


class FetchInstrumentDetailsLoggingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.backend = MagicMock(spec=ChangerBackend)
        self.backend.fetch_instrument_details = AsyncMock(
            return_value=[{"detail": "1"}]
        )

    async def test_fetch_instrument_details_logs_agent_name(self) -> None:
        tool = create_fetch_instrument_details_tool(self.backend, agent_name="changer")
        with self.assertLogs(
            "app.common.tools.fetch_instrument_details_tool", level="INFO"
        ) as cm:
            await tool.ainvoke(
                {"company_code": "1000", "financial_transaction": "FT-001"}
            )
        agent_names = [getattr(r, "agent_name", None) for r in cm.records]
        self.assertIn("changer", agent_names)


if __name__ == "__main__":
    unittest.main()
