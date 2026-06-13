from __future__ import annotations

from app.supervisor.dispatch_contract import (
    DispatchBackend,
    InProcessDispatchBackend,
)


def build_default_dispatch_backend(
    enforcer: object | None = None,
    data_access_plugin: object | None = None,
    memory_plugin: object | None = None,
) -> DispatchBackend:
    from app.changer.agent import ChangerAgent
    from app.proposal.agent import ProposalAgent

    if data_access_plugin is not None:
        from app.plugins.contracts import DataAccessPlugin

        if not isinstance(data_access_plugin, DataAccessPlugin):
            raise TypeError(
                f"Expected DataAccessPlugin, got {type(data_access_plugin).__name__}"
            )
        proposal_backend = data_access_plugin.create_proposal_backend()
        changer_backend = data_access_plugin.create_changer_backend()
        instrument_read_backend = data_access_plugin.create_instrument_read_backend()
    else:
        proposal_backend = None
        changer_backend = None
        instrument_read_backend = None

    if memory_plugin is None:
        from app.plugins.in_memory import InMemoryPlugin

        memory_plugin = InMemoryPlugin()

    proposal_agent = ProposalAgent(
        enforcer=enforcer,
        backend=proposal_backend,
        instrument_read_backend=instrument_read_backend,
        memory_plugin=memory_plugin,
        memory_namespace="proposal",
    )
    changer_agent = ChangerAgent(
        enforcer=enforcer,
        backend=changer_backend,
        memory_plugin=memory_plugin,
        memory_namespace="changer",
    )
    return InProcessDispatchBackend(
        routes={
            "proposal": proposal_agent.run,
            "changer": changer_agent.run,
        }
    )
