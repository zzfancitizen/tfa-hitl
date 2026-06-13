"""Compatibility wrapper for the new supervisor runtime."""

from __future__ import annotations

from app.common.types import AgentResponse
from app.supervisor.agent import SupervisorAgent


class SampleAgent(SupervisorAgent):
    """Backward-compatible alias used during the supervisor migration."""


__all__ = ["AgentResponse", "SampleAgent", "SupervisorAgent"]
