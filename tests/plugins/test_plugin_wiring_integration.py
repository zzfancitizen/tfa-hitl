from __future__ import annotations

import os
from unittest.mock import patch

from app.plugins.contracts import (
    CheckpointEvictor,
    ContextStore,
    DataAccessPlugin,
    MemoryPlugin,
)
from app.plugins.in_memory import InMemoryPlugin
from app.plugins.odata_data_access import EnvVarDataAccessPlugin
from app.plugins.resolver import resolve_data_access_plugin, resolve_memory_plugin
from app.plugins.stub_data_access import StubDataAccessPlugin


class TestAllAgentsAlignWithMemoryPlugin:
    def test_proposal_agent_has_no_checkpointer_parameter(self) -> None:
        import inspect

        from app.proposal.agent import ProposalAgent

        params = inspect.signature(ProposalAgent.__init__).parameters
        assert "checkpointer" not in params

    def test_changer_agent_has_no_checkpointer_parameter(self) -> None:
        import inspect

        from app.changer.agent import ChangerAgent

        params = inspect.signature(ChangerAgent.__init__).parameters
        assert "checkpointer" not in params

    def test_no_memory_saver_import_in_proposal(self) -> None:
        import pathlib

        root = pathlib.Path(__file__).resolve().parents[2]
        source = (root / "app" / "proposal" / "agent.py").read_text()
        assert "MemorySaver" not in source

    def test_no_memory_saver_import_in_changer(self) -> None:
        import pathlib

        root = pathlib.Path(__file__).resolve().parents[2]
        source = (root / "app" / "changer" / "agent.py").read_text()
        assert "MemorySaver" not in source


class TestPluginWiringEndToEnd:
    def test_default_plugins_produce_working_components(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            da = resolve_data_access_plugin()
            mem = resolve_memory_plugin()

        assert isinstance(da, DataAccessPlugin)
        assert isinstance(mem, MemoryPlugin)

        store = mem.create_context_store()
        assert isinstance(store, ContextStore)

        cp = mem.create_checkpointer()
        evictor = mem.create_evictor(cp)
        assert isinstance(evictor, CheckpointEvictor)

    def test_stub_plugin_produces_stub_backends(self) -> None:
        from app.changer.backend import StubChangerBackend
        from app.proposal.backend import StubProposalBackend

        plugin = StubDataAccessPlugin()
        assert isinstance(plugin.create_proposal_backend(), StubProposalBackend)
        assert isinstance(plugin.create_changer_backend(), StubChangerBackend)

    def test_env_var_plugin_fallback_matches_stub(self) -> None:
        from app.changer.backend import StubChangerBackend
        from app.proposal.backend import StubProposalBackend

        with patch.dict(os.environ, {}, clear=True):
            plugin = EnvVarDataAccessPlugin()
            pb = plugin.create_proposal_backend()
            cb = plugin.create_changer_backend()

        assert isinstance(pb, StubProposalBackend)
        assert isinstance(cb, StubChangerBackend)

    def test_memory_plugin_context_store_roundtrip(self) -> None:
        from app.common.types import CaseContext

        plugin = InMemoryPlugin()
        store = plugin.create_context_store()
        ctx = CaseContext(fields={"company_code": "1000", "case": "amount_increase"})
        store.set("test-ctx", ctx)
        retrieved = store.get("test-ctx")
        assert retrieved is not None
        assert retrieved.fields == {"company_code": "1000", "case": "amount_increase"}
