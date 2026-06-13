from __future__ import annotations

import functools
import importlib
import logging
import os

from app.plugins.contracts import DataAccessPlugin, MemoryPlugin

logger = logging.getLogger(__name__)

_DATA_ACCESS_PLUGINS: dict[str, str] = {
    "odata": "app.plugins.odata_data_access.EnvVarDataAccessPlugin",
    "stub": "app.plugins.stub_data_access.StubDataAccessPlugin",
    "mcp": "app.plugins.mcp_data_access.McpDataAccessPlugin",
}

_MEMORY_PLUGINS: dict[str, str] = {
    "in_memory": "app.plugins.in_memory.InMemoryPlugin",
    "agent_memory": "app.plugins.agent_memory.AgentMemoryPlugin",
}


def _import_class(dotted_path: str) -> type:
    """Import a class from a dotted path. Only call with trusted registry values."""
    module_path, _, class_name = dotted_path.rpartition(".")
    module = importlib.import_module(module_path)
    return getattr(module, class_name)


@functools.lru_cache(maxsize=1)
def resolve_data_access_plugin() -> DataAccessPlugin:
    # Default kept as "odata" so unit tests and unconfigured dev environments
    # gracefully degrade to stub backends via EnvVarDataAccessPlugin (which
    # falls back to StubProposalBackend / StubChangerBackend when no
    # destination env vars are set). Production sets DATA_ACCESS_PLUGIN=mcp
    # explicitly via app.yaml — see review H7 + tests/test_deployment_manifest.py.
    key = os.environ.get("DATA_ACCESS_PLUGIN", "odata")
    dotted = _DATA_ACCESS_PLUGINS.get(key)
    if dotted is None:
        available = ", ".join(sorted(_DATA_ACCESS_PLUGINS.keys()))
        raise ValueError(f"Unknown DATA_ACCESS_PLUGIN '{key}'. Available: {available}")
    cls = _import_class(dotted)
    instance = cls()
    if not isinstance(instance, DataAccessPlugin):
        raise TypeError(f"{cls.__name__} does not satisfy DataAccessPlugin protocol")
    logger.info("plugin.resolved", extra={"plugin_type": "data_access", "key": key})
    return instance


@functools.lru_cache(maxsize=1)
def resolve_memory_plugin() -> MemoryPlugin:
    key = os.environ.get("MEMORY_PLUGIN", "in_memory")
    dotted = _MEMORY_PLUGINS.get(key)
    if dotted is None:
        available = ", ".join(sorted(_MEMORY_PLUGINS.keys()))
        raise ValueError(f"Unknown MEMORY_PLUGIN '{key}'. Available: {available}")
    cls = _import_class(dotted)
    instance = cls()
    if not isinstance(instance, MemoryPlugin):
        raise TypeError(f"{cls.__name__} does not satisfy MemoryPlugin protocol")
    logger.info("plugin.resolved", extra={"plugin_type": "memory", "key": key})
    return instance
