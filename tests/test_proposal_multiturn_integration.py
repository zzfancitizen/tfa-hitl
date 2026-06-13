from __future__ import annotations

import asyncio
import json
import unittest
from unittest.mock import AsyncMock


class DispatchToSpecialistTests(unittest.TestCase):
    """Integration tests for ``dispatch_to_specialist``.

    With the single-tool design (no DispatchStore), the supervisor must
    pass every parameter the specialist needs in ``normalized_user_request``.
    These tests pin the basic dispatch round-trip behaviour.
    """

    def test_dispatch_invokes_backend_with_target(self) -> None:
        from app.supervisor.tools.dispatch_tools import (
            create_dispatch_to_specialist_tool,
        )

        backend = AsyncMock()
        backend.prepare.return_value = "specialist response"
        tool = create_dispatch_to_specialist_tool(
            dispatch_backend=backend,
            context_id_provider=lambda: "ctx-1",
        )

        result = asyncio.run(
            tool.ainvoke(
                {
                    "target_agent_name": "proposal",
                    "normalized_user_request": "Increase amount for deal 123",
                }
            )
        )
        parsed = json.loads(result)
        self.assertEqual(parsed["preview"], "specialist response")
        self.assertEqual(parsed["dispatch_plan"]["target_agent_name"], "proposal")
        self.assertEqual(parsed["dispatch_plan"]["context_id"], "ctx-1")

    def test_followup_dispatch_carries_resolved_deal(self) -> None:
        """Supervisor resolves anaphoric references and passes them in
        ``normalized_user_request``. The specialist sees the concrete
        deal number, not "the 1st proposal".
        """
        from app.supervisor.tools.dispatch_tools import (
            create_dispatch_to_specialist_tool,
        )

        backend = AsyncMock()
        backend.prepare.return_value = "ok"
        tool = create_dispatch_to_specialist_tool(
            dispatch_backend=backend,
            context_id_provider=lambda: "ctx-shared",
        )

        asyncio.run(
            tool.ainvoke(
                {
                    "target_agent_name": "proposal",
                    "normalized_user_request": (
                        "Fetch cash flows for deal 1010/1000000001698 "
                        "(the 1st proposal returned earlier)."
                    ),
                }
            )
        )

        call_kwargs = backend.prepare.call_args
        plan = call_kwargs.args[0] if call_kwargs.args else call_kwargs.kwargs["plan"]
        self.assertEqual(plan.target_agent_name, "proposal")
        self.assertIn("1010/1000000001698", plan.normalized_user_request)

    def test_changer_dispatch_target(self) -> None:
        from app.supervisor.tools.dispatch_tools import (
            create_dispatch_to_specialist_tool,
        )

        backend = AsyncMock()
        backend.prepare.return_value = "executed"
        tool = create_dispatch_to_specialist_tool(
            dispatch_backend=backend,
            context_id_provider=lambda: "ctx-2",
        )

        result = asyncio.run(
            tool.ainvoke(
                {
                    "target_agent_name": "changer",
                    "normalized_user_request": "Book amount increase on deal X",
                }
            )
        )
        parsed = json.loads(result)
        self.assertEqual(parsed["dispatch_plan"]["target_agent_name"], "changer")


if __name__ == "__main__":
    unittest.main()
