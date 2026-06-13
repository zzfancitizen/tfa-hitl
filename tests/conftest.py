from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, MagicMock


@pytest.fixture
def mock_llm() -> MagicMock:
    llm = MagicMock()
    llm.ainvoke = AsyncMock(return_value=MagicMock(content="test", tool_calls=[]))
    llm.bind_tools = MagicMock(return_value=llm)
    return llm


@pytest.fixture
def mock_memory_plugin() -> MagicMock:
    plugin = MagicMock()
    plugin.create_context_store.return_value = MagicMock()
    plugin.create_checkpointer.return_value = MagicMock()
    plugin.create_evictor.return_value = MagicMock()
    return plugin
