"""Supervisor runtime package."""

__all__ = ["SupervisorAgent"]


def __getattr__(name: str):
    if name == "SupervisorAgent":
        from app.supervisor.agent import SupervisorAgent

        return SupervisorAgent
    raise AttributeError(name)
