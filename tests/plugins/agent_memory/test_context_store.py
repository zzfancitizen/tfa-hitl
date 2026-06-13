from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock


from app.common.types import CaseContext


class TestAgentMemoryContextStoreGet:
    def test_get_returns_none_for_session_without_metadata(self) -> None:
        from app.plugins.agent_memory.context_store import AgentMemoryContextStore

        client = MagicMock()
        client.get_or_create_session = AsyncMock(return_value="session-123")
        client.get_session = AsyncMock(
            return_value={"id": "session-123", "metadata": None}
        )

        store = AgentMemoryContextStore(
            client, agent_id="agent-1", invoker_id="invoker-1"
        )
        result = store.get("context-1")

        assert result is None

    def test_get_returns_none_for_session_with_empty_metadata(self) -> None:
        from app.plugins.agent_memory.context_store import AgentMemoryContextStore

        client = MagicMock()
        client.get_or_create_session = AsyncMock(return_value="session-123")
        client.get_session = AsyncMock(
            return_value={"id": "session-123", "metadata": ""}
        )

        store = AgentMemoryContextStore(
            client, agent_id="agent-1", invoker_id="invoker-1"
        )
        result = store.get("context-1")

        assert result is None

    def test_get_returns_none_when_case_context_key_missing(self) -> None:
        from app.plugins.agent_memory.context_store import AgentMemoryContextStore

        client = MagicMock()
        client.get_or_create_session = AsyncMock(return_value="session-123")
        client.get_session = AsyncMock(
            return_value={
                "id": "session-123",
                "metadata": json.dumps({"other_key": "value"}),
            }
        )

        store = AgentMemoryContextStore(
            client, agent_id="agent-1", invoker_id="invoker-1"
        )
        result = store.get("context-1")

        assert result is None

    def test_get_returns_case_context_when_present(self) -> None:
        from app.plugins.agent_memory.context_store import AgentMemoryContextStore

        client = MagicMock()
        client.get_or_create_session = AsyncMock(return_value="session-123")
        metadata = {
            "treasury_case_context": {"company_code": "1000", "currency": "EUR"}
        }
        client.get_session = AsyncMock(
            return_value={"id": "session-123", "metadata": json.dumps(metadata)}
        )

        store = AgentMemoryContextStore(
            client, agent_id="agent-1", invoker_id="invoker-1"
        )
        result = store.get("context-1")

        assert result is not None
        assert result.fields == {"company_code": "1000", "currency": "EUR"}

    def test_get_calls_client_with_correct_args(self) -> None:
        from app.plugins.agent_memory.context_store import AgentMemoryContextStore

        client = MagicMock()
        client.get_or_create_session = AsyncMock(return_value="session-123")
        client.get_session = AsyncMock(
            return_value={"id": "session-123", "metadata": None}
        )

        store = AgentMemoryContextStore(
            client, agent_id="agent-1", invoker_id="invoker-1"
        )
        store.get("context-1")

        client.get_or_create_session.assert_called_once_with(
            "context-1", "agent-1", "invoker-1"
        )
        client.get_session.assert_called_once_with("session-123")

    def test_get_returns_none_on_exception(self) -> None:
        from app.plugins.agent_memory.context_store import AgentMemoryContextStore

        client = MagicMock()
        client.get_or_create_session = AsyncMock(side_effect=Exception("Network error"))

        store = AgentMemoryContextStore(
            client, agent_id="agent-1", invoker_id="invoker-1"
        )
        result = store.get("context-1")

        assert result is None


class TestAgentMemoryContextStoreSet:
    def test_set_updates_metadata_with_case_context(self) -> None:
        from app.plugins.agent_memory.context_store import AgentMemoryContextStore

        client = MagicMock()
        client.get_or_create_session = AsyncMock(return_value="session-123")
        client.get_session = AsyncMock(
            return_value={"id": "session-123", "metadata": None}
        )
        client.update_session = AsyncMock(return_value={})

        store = AgentMemoryContextStore(
            client, agent_id="agent-1", invoker_id="invoker-1"
        )
        ctx = CaseContext(fields={"company_code": "1000"})
        store.set("context-1", ctx)

        client.update_session.assert_called_once()
        call_args = client.update_session.call_args
        assert call_args[0][0] == "session-123"
        assert call_args[1]["metadata"]["treasury_case_context"] == {
            "company_code": "1000"
        }

    def test_set_preserves_existing_metadata_keys(self) -> None:
        from app.plugins.agent_memory.context_store import AgentMemoryContextStore

        client = MagicMock()
        client.get_or_create_session = AsyncMock(return_value="session-123")
        existing_metadata = {"memoryGeneration": {"threshold": 5}, "other": "value"}
        client.get_session = AsyncMock(
            return_value={
                "id": "session-123",
                "metadata": json.dumps(existing_metadata),
            }
        )
        client.update_session = AsyncMock(return_value={})

        store = AgentMemoryContextStore(
            client, agent_id="agent-1", invoker_id="invoker-1"
        )
        ctx = CaseContext(fields={"company_code": "1000"})
        store.set("context-1", ctx)

        call_args = client.update_session.call_args
        updated_metadata = call_args[1]["metadata"]
        assert updated_metadata["memoryGeneration"] == {"threshold": 5}
        assert updated_metadata["other"] == "value"
        assert updated_metadata["treasury_case_context"] == {"company_code": "1000"}

    def test_set_handles_invalid_existing_metadata_json(self) -> None:
        from app.plugins.agent_memory.context_store import AgentMemoryContextStore

        client = MagicMock()
        client.get_or_create_session = AsyncMock(return_value="session-123")
        client.get_session = AsyncMock(
            return_value={"id": "session-123", "metadata": "invalid-json"}
        )
        client.update_session = AsyncMock(return_value={})

        store = AgentMemoryContextStore(
            client, agent_id="agent-1", invoker_id="invoker-1"
        )
        ctx = CaseContext(fields={"company_code": "1000"})
        store.set("context-1", ctx)

        call_args = client.update_session.call_args
        updated_metadata = call_args[1]["metadata"]
        assert updated_metadata["treasury_case_context"] == {"company_code": "1000"}

    def test_set_does_not_raise_on_exception(self) -> None:
        from app.plugins.agent_memory.context_store import AgentMemoryContextStore

        client = MagicMock()
        client.get_or_create_session = AsyncMock(side_effect=Exception("Network error"))

        store = AgentMemoryContextStore(
            client, agent_id="agent-1", invoker_id="invoker-1"
        )
        ctx = CaseContext(fields={"company_code": "1000"})
        store.set("context-1", ctx)


class TestAgentMemoryContextStoreEvict:
    def test_evict_returns_zero(self) -> None:
        from app.plugins.agent_memory.context_store import AgentMemoryContextStore

        client = MagicMock()
        store = AgentMemoryContextStore(
            client, agent_id="agent-1", invoker_id="invoker-1"
        )

        result = store.evict()

        assert result == 0


class TestAgentMemoryContextStoreMetadataTypeHandling:
    def test_get_handles_metadata_as_dict(self) -> None:
        from app.plugins.agent_memory.context_store import AgentMemoryContextStore

        client = MagicMock()
        client.get_or_create_session = AsyncMock(return_value="session-123")
        client.get_session = AsyncMock(
            return_value={
                "id": "session-123",
                "metadata": {
                    "treasury_case_context": {"company_code": "1000", "currency": "EUR"}
                },
            }
        )

        store = AgentMemoryContextStore(
            client, agent_id="agent-1", invoker_id="invoker-1"
        )
        result = store.get("context-1")

        assert result is not None
        assert result.fields == {"company_code": "1000", "currency": "EUR"}

    def test_get_handles_metadata_as_dict_without_case_context(self) -> None:
        from app.plugins.agent_memory.context_store import AgentMemoryContextStore

        client = MagicMock()
        client.get_or_create_session = AsyncMock(return_value="session-123")
        client.get_session = AsyncMock(
            return_value={
                "id": "session-123",
                "metadata": {"other_key": "value"},
            }
        )

        store = AgentMemoryContextStore(
            client, agent_id="agent-1", invoker_id="invoker-1"
        )
        result = store.get("context-1")

        assert result is None

    def test_set_handles_existing_metadata_as_dict(self) -> None:
        from app.plugins.agent_memory.context_store import AgentMemoryContextStore

        client = MagicMock()
        client.get_or_create_session = AsyncMock(return_value="session-123")
        client.get_session = AsyncMock(
            return_value={
                "id": "session-123",
                "metadata": {"memoryGeneration": {"threshold": 5}, "other": "value"},
            }
        )
        client.update_session = AsyncMock(return_value={})

        store = AgentMemoryContextStore(
            client, agent_id="agent-1", invoker_id="invoker-1"
        )
        ctx = CaseContext(fields={"company_code": "1000"})
        store.set("context-1", ctx)

        call_args = client.update_session.call_args
        updated_metadata = call_args[1]["metadata"]
        assert updated_metadata["memoryGeneration"] == {"threshold": 5}
        assert updated_metadata["other"] == "value"
        assert updated_metadata["treasury_case_context"] == {"company_code": "1000"}

    def test_get_returns_none_for_non_string_non_dict_metadata(self) -> None:
        from app.plugins.agent_memory.context_store import AgentMemoryContextStore

        client = MagicMock()
        client.get_or_create_session = AsyncMock(return_value="session-123")
        client.get_session = AsyncMock(
            return_value={
                "id": "session-123",
                "metadata": 12345,
            }
        )

        store = AgentMemoryContextStore(
            client, agent_id="agent-1", invoker_id="invoker-1"
        )
        result = store.get("context-1")

        assert result is None

    def test_set_handles_non_string_non_dict_metadata(self) -> None:
        from app.plugins.agent_memory.context_store import AgentMemoryContextStore

        client = MagicMock()
        client.get_or_create_session = AsyncMock(return_value="session-123")
        client.get_session = AsyncMock(
            return_value={
                "id": "session-123",
                "metadata": 12345,
            }
        )
        client.update_session = AsyncMock(return_value={})

        store = AgentMemoryContextStore(
            client, agent_id="agent-1", invoker_id="invoker-1"
        )
        ctx = CaseContext(fields={"company_code": "1000"})
        store.set("context-1", ctx)

        call_args = client.update_session.call_args
        updated_metadata = call_args[1]["metadata"]
        assert updated_metadata["treasury_case_context"] == {"company_code": "1000"}
