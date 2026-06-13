from __future__ import annotations

from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock, MagicMock

import httpx


class TestAgentMemoryEvictorEvict:
    def test_evict_deletes_sessions_older_than_ttl(self) -> None:
        from app.plugins.agent_memory.evictor import AgentMemoryEvictor

        now = datetime.now(timezone.utc)
        old_time = (now - timedelta(seconds=1300)).isoformat()
        recent_time = (now - timedelta(seconds=100)).isoformat()

        client = MagicMock()
        client.list_sessions = AsyncMock(
            return_value={
                "sessions": [
                    {"id": "session-old", "updatedAt": old_time},
                    {"id": "session-recent", "updatedAt": recent_time},
                ]
            }
        )
        client.delete_session = AsyncMock(return_value=True)

        evictor = AgentMemoryEvictor(client, agent_id="agent-1", ttl_seconds=1200.0)
        result = evictor.evict()

        assert result == 1
        client.delete_session.assert_called_once_with("session-old")

    def test_evict_returns_zero_when_no_old_sessions(self) -> None:
        from app.plugins.agent_memory.evictor import AgentMemoryEvictor

        now = datetime.now(timezone.utc)
        recent_time = (now - timedelta(seconds=100)).isoformat()

        client = MagicMock()
        client.list_sessions = AsyncMock(
            return_value={
                "sessions": [
                    {"id": "session-recent", "updatedAt": recent_time},
                ]
            }
        )
        client.delete_session = AsyncMock(return_value=True)

        evictor = AgentMemoryEvictor(client, agent_id="agent-1", ttl_seconds=1200.0)
        result = evictor.evict()

        assert result == 0
        client.delete_session.assert_not_called()

    def test_evict_returns_zero_when_no_sessions(self) -> None:
        from app.plugins.agent_memory.evictor import AgentMemoryEvictor

        client = MagicMock()
        client.list_sessions = AsyncMock(return_value={"sessions": []})
        client.delete_session = AsyncMock(return_value=True)

        evictor = AgentMemoryEvictor(client, agent_id="agent-1", ttl_seconds=1200.0)
        result = evictor.evict()

        assert result == 0

    def test_evict_calls_list_sessions_with_correct_args(self) -> None:
        from app.plugins.agent_memory.evictor import AgentMemoryEvictor

        client = MagicMock()
        client.list_sessions = AsyncMock(return_value={"sessions": []})

        evictor = AgentMemoryEvictor(client, agent_id="agent-1", ttl_seconds=1200.0)
        evictor.evict()

        client.list_sessions.assert_called_once_with(
            agent_id="agent-1",
            limit=100,
            order_by="updatedAt asc",
        )

    def test_evict_handles_z_suffix_in_timestamp(self) -> None:
        from app.plugins.agent_memory.evictor import AgentMemoryEvictor

        now = datetime.now(timezone.utc)
        old_time = (now - timedelta(seconds=1300)).strftime("%Y-%m-%dT%H:%M:%SZ")

        client = MagicMock()
        client.list_sessions = AsyncMock(
            return_value={
                "sessions": [
                    {"id": "session-old", "updatedAt": old_time},
                ]
            }
        )
        client.delete_session = AsyncMock(return_value=True)

        evictor = AgentMemoryEvictor(client, agent_id="agent-1", ttl_seconds=1200.0)
        result = evictor.evict()

        assert result == 1

    def test_evict_returns_zero_on_exception(self) -> None:
        from app.plugins.agent_memory.evictor import AgentMemoryEvictor

        client = MagicMock()
        client.list_sessions = AsyncMock(side_effect=Exception("Network error"))

        evictor = AgentMemoryEvictor(client, agent_id="agent-1", ttl_seconds=1200.0)
        result = evictor.evict()

        assert result == 0

    def test_evict_uses_custom_ttl(self) -> None:
        from app.plugins.agent_memory.evictor import AgentMemoryEvictor

        now = datetime.now(timezone.utc)
        time_500s_ago = (now - timedelta(seconds=500)).isoformat()

        client = MagicMock()
        client.list_sessions = AsyncMock(
            return_value={
                "sessions": [
                    {"id": "session-1", "updatedAt": time_500s_ago},
                ]
            }
        )
        client.delete_session = AsyncMock(return_value=True)

        evictor = AgentMemoryEvictor(client, agent_id="agent-1", ttl_seconds=300.0)
        result = evictor.evict()

        assert result == 1

    def test_evict_skips_sessions_without_updated_at(self) -> None:
        from app.plugins.agent_memory.evictor import AgentMemoryEvictor

        client = MagicMock()
        client.list_sessions = AsyncMock(
            return_value={
                "sessions": [
                    {"id": "session-1", "updatedAt": None},
                    {"id": "session-2"},
                ]
            }
        )
        client.delete_session = AsyncMock(return_value=True)

        evictor = AgentMemoryEvictor(client, agent_id="agent-1", ttl_seconds=1200.0)
        result = evictor.evict()

        assert result == 0
        client.delete_session.assert_not_called()

    def test_evict_continues_when_some_deletes_fail(self) -> None:
        from app.plugins.agent_memory.evictor import AgentMemoryEvictor

        now = datetime.now(timezone.utc)
        old_time = (now - timedelta(seconds=2000)).isoformat()

        client = MagicMock()
        client.list_sessions = AsyncMock(
            return_value={
                "sessions": [
                    {"id": "session-1", "updatedAt": old_time},
                    {"id": "session-2", "updatedAt": old_time},
                    {"id": "session-3", "updatedAt": old_time},
                ]
            }
        )

        async def _delete_side_effect(session_id: str) -> bool:
            if session_id == "session-2":
                raise Exception("Network error")
            return True

        client.delete_session = AsyncMock(side_effect=_delete_side_effect)

        evictor = AgentMemoryEvictor(client, agent_id="agent-1", ttl_seconds=1200.0)
        result = evictor.evict()

        assert result == 2
        assert client.delete_session.call_count == 3

    def test_evict_skips_when_already_running(self) -> None:
        from app.plugins.agent_memory.evictor import AgentMemoryEvictor

        client = MagicMock()
        client.list_sessions = AsyncMock(return_value={"sessions": []})

        evictor = AgentMemoryEvictor(client, agent_id="agent-1", ttl_seconds=1200.0)
        evictor._lock.acquire()
        try:
            result = evictor.evict()
        finally:
            evictor._lock.release()

        assert result == 0
        client.list_sessions.assert_not_called()

    def test_evict_counts_404_as_already_deleted(self) -> None:
        from app.plugins.agent_memory.evictor import AgentMemoryEvictor

        now = datetime.now(timezone.utc)
        old_time = (now - timedelta(seconds=2000)).isoformat()

        client = MagicMock()
        client.list_sessions = AsyncMock(
            return_value={
                "sessions": [
                    {"id": "session-1", "updatedAt": old_time},
                    {"id": "session-gone", "updatedAt": old_time},
                    {"id": "session-3", "updatedAt": old_time},
                ]
            }
        )

        mock_response = MagicMock()
        mock_response.status_code = 404
        mock_response.text = "Not Found"
        mock_request = MagicMock()

        async def _delete_side_effect(session_id: str) -> bool:
            if session_id == "session-gone":
                raise httpx.HTTPStatusError(
                    "Not Found", request=mock_request, response=mock_response
                )
            return True

        client.delete_session = AsyncMock(side_effect=_delete_side_effect)

        evictor = AgentMemoryEvictor(client, agent_id="agent-1", ttl_seconds=1200.0)
        result = evictor.evict()

        assert result == 2
        assert client.delete_session.call_count == 3
