from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch


def _make_client() -> "AgentMemoryClient":
    from app.plugins.agent_memory.client import AgentMemoryClient

    return AgentMemoryClient(
        base_url="https://test.example.com",
        token_url="https://auth.example.com/oauth/token",
        client_id="test-client",
        client_secret="test-secret",
    )


class TestGetChatHistoryOrdering:
    def test_get_chat_history_uses_orderby_created_at_ascending(self) -> None:
        client = _make_client()

        with patch.object(
            client, "_make_request", new_callable=AsyncMock
        ) as mock_request:
            mock_request.return_value = {"value": []}

            asyncio.run(client.get_chat_history("session-123", limit=50, offset=0))

            mock_request.assert_called_once()
            call_args = mock_request.call_args
            endpoint = call_args[0][1]

            assert "$orderby=createdAt asc" in endpoint

    def test_get_chat_history_preserves_message_order_from_api(self) -> None:
        client = _make_client()

        api_messages = [
            {"role": "human", "content": "First", "createdAt": "2026-04-25T11:55:16Z"},
            {"role": "ai", "content": "Second", "createdAt": "2026-04-25T11:55:22Z"},
            {"role": "human", "content": "Third", "createdAt": "2026-04-25T11:55:29Z"},
        ]

        with patch.object(
            client, "_make_request", new_callable=AsyncMock
        ) as mock_request:
            mock_request.return_value = {"value": api_messages}

            result = asyncio.run(client.get_chat_history("session-123"))

            assert len(result) == 3
            assert result[0]["content"] == "First"
            assert result[1]["content"] == "Second"
            assert result[2]["content"] == "Third"


class TestConnectionPooling:
    def test_http_client_is_none_after_init(self) -> None:
        client = _make_client()
        assert client._http_client is None

    def test_get_http_client_creates_client_on_first_call(self) -> None:
        client = _make_client()
        http_client = client._get_http_client()
        assert http_client is not None
        assert client._http_client is http_client

    def test_get_http_client_returns_same_instance(self) -> None:
        client = _make_client()
        first = client._get_http_client()
        second = client._get_http_client()
        assert first is second

    def test_close_shuts_down_pooled_client(self) -> None:
        client = _make_client()
        http_client = client._get_http_client()

        with patch.object(http_client, "aclose", new_callable=AsyncMock) as mock_aclose:
            asyncio.run(client.close())
            mock_aclose.assert_called_once()

        assert client._http_client is None

    def test_close_is_noop_when_no_client(self) -> None:
        client = _make_client()
        asyncio.run(client.close())

    def test_http_client_recreated_when_loop_id_changes(self) -> None:
        client = _make_client()
        http1 = client._get_http_client()
        client._http_client_loop_id = -1
        http2 = client._get_http_client()
        assert http1 is not http2


class TestSessionCacheIntegration:
    def test_get_session_caches_response(self) -> None:
        client = _make_client()
        session_data = {"id": "s1", "metadata": {}}

        with patch.object(
            client, "_make_request", new_callable=AsyncMock
        ) as mock_request:
            mock_request.return_value = session_data

            first = asyncio.run(client.get_session("s1"))
            second = asyncio.run(client.get_session("s1"))

            assert first == session_data
            assert second == session_data
            mock_request.assert_called_once()

    def test_update_session_updates_cache(self) -> None:
        client = _make_client()
        updated_data = {"id": "s1", "metadata": '{"key": "new"}'}

        with patch.object(
            client, "_make_request", new_callable=AsyncMock
        ) as mock_request:
            mock_request.return_value = updated_data

            asyncio.run(client.update_session("s1", metadata={"key": "new"}))
            cached = asyncio.run(client.get_session("s1"))

            assert cached == updated_data
            assert mock_request.call_count == 1

    def test_delete_session_invalidates_cache(self) -> None:
        client = _make_client()
        session_data = {"id": "s1", "metadata": {}}

        with patch.object(
            client, "_make_request", new_callable=AsyncMock
        ) as mock_request:
            mock_request.return_value = session_data
            asyncio.run(client.get_session("s1"))
            assert mock_request.call_count == 1

            mock_request.return_value = {}
            asyncio.run(client.delete_session("s1"))

            mock_request.return_value = session_data
            asyncio.run(client.get_session("s1"))
            assert mock_request.call_count == 3

    def test_session_validation_bypasses_cache(self) -> None:
        client = _make_client()
        session_data = {"id": "s1", "metadata": {}}

        with patch.object(
            client, "_make_request", new_callable=AsyncMock
        ) as mock_request:
            mock_request.return_value = session_data

            asyncio.run(client.get_session("s1"))
            assert mock_request.call_count == 1

            client._session_map["ctx-1"] = "s1"
            asyncio.run(client.get_or_create_session("ctx-1", "agent-1", "invoker-1"))
            assert mock_request.call_count == 2

    def test_add_chat_messages_invalidates_session_cache(self) -> None:
        """Test C — BUG #3 regression.

        ``add_chat_messages`` mutates server-side session metadata
        (``updatedAt``, ``messagesSinceLastGeneration``, ...). The local
        60-second ``_session_cache`` must be invalidated so the next
        ``get_session`` refetches the new state from the server.
        """
        client = _make_client()
        old_session = {"id": "s1", "metadata": '{"key": "old"}'}
        new_session = {"id": "s1", "metadata": '{"key": "new"}'}

        with patch.object(
            client, "_make_request", new_callable=AsyncMock
        ) as mock_request:
            mock_request.return_value = old_session
            asyncio.run(client.get_session("s1"))
            assert mock_request.call_count == 1

            mock_request.return_value = {"success": True, "createdCount": 1}
            asyncio.run(
                client.add_chat_messages("s1", [{"role": "human", "content": "x"}])
            )

            mock_request.return_value = new_session
            refetched = asyncio.run(client.get_session("s1"))
            assert refetched == new_session
