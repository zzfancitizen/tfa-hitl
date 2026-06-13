"""
Agent Memory Client for integrating with Agent Memory service.

Handles OAuth2 authentication, session management, and memory operations.
"""

import asyncio
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from app.plugins.agent_memory.cache import SessionCache

logger = logging.getLogger(__name__)

# API endpoint constants
SESSION_BASE_PATH = "/odata/v4/session/Sessions"


class AgentMemoryClient:
    """Client for Agent Memory service integration."""

    def __init__(
        self,
        base_url: str | None = None,
        token_url: str | None = None,
        client_id: str | None = None,
        client_secret: str | None = None,
        timeout: float = 5.0,
    ):
        """Initialize Agent Memory client.

        Args:
            base_url: Base URL for Agent Memory service
            token_url: OAuth2 token endpoint
            client_id: OAuth2 client ID
            client_secret: OAuth2 client secret
            timeout: Timeout in seconds for API calls
        """
        self.base_url = base_url or os.getenv(
            "AGENT_MEMORY_BASE_URL",
            "https://agent-memory-preview.cfapps.eu12.hana.ondemand.com",
        )
        self.token_url = token_url or os.getenv(
            "AGENT_MEMORY_TOKEN_URL",
            "https://agentmemory-as-a-service.authentication.eu12.hana.ondemand.com/oauth/token",
        )
        self.client_id = client_id or os.getenv("AGENT_MEMORY_CLIENT_ID")
        self.client_secret = client_secret or os.getenv("AGENT_MEMORY_CLIENT_SECRET")
        self.timeout = timeout

        # Token caching
        self._token: str | None = None
        self._token_expires_at: datetime | None = None

        # Optional fixed session ID from environment
        self.fixed_session_id = os.getenv("SESSION_ID")

        # Session mapping: context_id -> session_id
        self._session_map: dict[str, str] = {}

        # Session data cache (reduces get_session HTTP calls)
        self._session_cache = SessionCache(ttl_seconds=60.0)

        # Concurrency guards
        self._token_lock = asyncio.Lock()
        self._session_locks: dict[str, asyncio.Lock] = {}

        # Pooled HTTP client (lazy init, per event loop)
        self._http_client: httpx.AsyncClient | None = None
        self._http_client_loop_id: int | None = None

    def _get_http_client(self) -> httpx.AsyncClient:
        try:
            current_loop_id = id(asyncio.get_running_loop())
        except RuntimeError:
            current_loop_id = None

        if (
            self._http_client is not None
            and self._http_client_loop_id != current_loop_id
        ):
            self._http_client = None

        if self._http_client is None:
            self._http_client = httpx.AsyncClient(
                timeout=httpx.Timeout(self.timeout),
                limits=httpx.Limits(
                    max_connections=10,
                    max_keepalive_connections=5,
                ),
            )
            self._http_client_loop_id = current_loop_id
        return self._http_client

    async def close(self) -> None:
        if self._http_client is not None:
            await self._http_client.aclose()
            self._http_client = None

    async def _get_token(self) -> str:
        """Get OAuth2 token with caching and refresh.

        Returns:
            Access token

        Raises:
            Exception: If token fetch fails
        """
        # Return cached token if still valid (fast path, no lock)
        if (
            self._token
            and self._token_expires_at
            and datetime.now(timezone.utc) < self._token_expires_at
        ):
            return self._token

        async with self._token_lock:
            # Double-check after acquiring lock
            if (
                self._token
                and self._token_expires_at
                and datetime.now(timezone.utc) < self._token_expires_at
            ):
                return self._token

            # Fetch new token
            try:
                client = self._get_http_client()
                response = await client.post(
                    self.token_url,
                    auth=(self.client_id, self.client_secret),
                    data={"grant_type": "client_credentials"},
                )
                response.raise_for_status()
                data = response.json()

                self._token = data["access_token"]
                # Set expiry with 60s buffer
                expires_in = data.get("expires_in", 3600)
                self._token_expires_at = datetime.now(timezone.utc) + timedelta(
                    seconds=expires_in - 60
                )

                logger.info("Successfully refreshed Agent Memory OAuth token")
                return self._token
            except Exception as e:
                logger.error("Failed to get Agent Memory OAuth token: %s", e)
                raise

    async def _make_request(
        self, method: str, endpoint: str, **kwargs
    ) -> dict[str, Any]:
        """Make authenticated request to Agent Memory service.

        Args:
            method: HTTP method (GET, POST, etc.)
            endpoint: API endpoint path
            **kwargs: Additional arguments for httpx request

        Returns:
            Response JSON data

        Raises:
            Exception: If request fails
        """
        token = await self._get_token()
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }

        url = f"{self.base_url}{endpoint}"

        try:
            client = self._get_http_client()
            response = await client.request(method, url, headers=headers, **kwargs)
            response.raise_for_status()

            # Handle empty responses (DELETE returns 204 No Content)
            if response.status_code == 204 or not response.content:
                return {}

            return response.json()
        except httpx.TimeoutException:
            logger.error("Timeout calling Agent Memory: %s", endpoint)
            raise
        except httpx.HTTPStatusError as e:
            logger.error(
                "HTTP error from Agent Memory: %s - %s",
                e.response.status_code,
                e.response.text,
            )
            raise
        except Exception as e:
            logger.error("Error calling Agent Memory: %s", e)
            raise

    async def get_or_create_session(
        self,
        context_id: str,
        agent_id: str,
        invoker_id: str,
        metadata: dict | None = None,
    ) -> str:
        """Get existing session or create new one for context_id.

        Lookup order:
        1. In-memory _session_map cache (fast path, same-process)
        2. External service query via OData $filter on metadata._context_id
           (cross-pod discovery)
        3. Create new session with _context_id stored in metadata
           (future pods can discover it via step 2)

        Args:
            context_id: A2A context ID (may include namespace prefix)
            agent_id: Agent identifier
            invoker_id: User/invoker identifier
            metadata: Optional metadata for session creation

        Returns:
            Session ID
        """
        if self.fixed_session_id:
            logger.info(
                "Using fixed session ID from environment: %s", self.fixed_session_id
            )
            return self.fixed_session_id

        # Fast path: already resolved (no lock needed)
        cached_session_id = self._session_map.get(context_id)
        if cached_session_id:
            try:
                await self._make_request(
                    "GET", f"{SESSION_BASE_PATH}({cached_session_id})"
                )
                return cached_session_id
            except Exception:
                logger.warning(
                    "Cached session no longer exists",
                    extra={
                        "context_id": context_id,
                        "stale_session_id": cached_session_id,
                    },
                )
                del self._session_map[context_id]
                self._session_cache.invalidate(cached_session_id)

        # Acquire per-context lock to prevent duplicate creation
        if context_id not in self._session_locks:
            self._session_locks[context_id] = asyncio.Lock()
        async with self._session_locks[context_id]:
            # Double-check after acquiring lock
            if context_id in self._session_map:
                return self._session_map[context_id]

            found_id = await self._find_session_by_context_id(context_id, agent_id)
            if found_id:
                self._session_map[context_id] = found_id
                logger.info(
                    "Recovered session from external service: %s for context: %s",
                    found_id,
                    context_id,
                )
                return found_id

            try:
                metadata_dict = dict(metadata or {})
                metadata_dict["_context_id"] = context_id
                response = await self._make_request(
                    "POST",
                    SESSION_BASE_PATH,
                    json={
                        "agentId": agent_id,
                        "invokerId": invoker_id,
                        "metadata": json.dumps(metadata_dict),
                    },
                )
                logger.info("get_or_create_session response: %s", response)
                session_id = response.get("id")
                if not session_id:
                    raise ValueError("No id returned from createSession")

                self._session_map[context_id] = session_id
                logger.info(
                    "Created Agent Memory session: %s for context: %s",
                    session_id,
                    context_id,
                )
                return session_id
            except Exception as e:
                logger.error("Failed to create Agent Memory session: %s", e)
                raise

    async def _find_session_by_context_id(
        self, context_id: str, agent_id: str
    ) -> str | None:
        safe_agent = agent_id.replace("'", "''")
        search_key = f'"_context_id":"{context_id}"'
        safe_search = search_key.replace("'", "''")
        endpoint = (
            f"{SESSION_BASE_PATH}"
            f"?$filter=agentId eq '{safe_agent}'"
            f" and contains(metadata,'{safe_search}')"
            f"&$top=1&$orderby=updatedAt desc"
        )
        try:
            response = await self._make_request("GET", endpoint)
            sessions = response.get("value", [])
            if sessions:
                session_id = sessions[0]["id"]
                logger.info(
                    "session.found_by_context_id",
                    extra={
                        "context_id": context_id,
                        "session_id": session_id,
                    },
                )
                return session_id
        except Exception:
            logger.warning(
                "session.find_by_context_id_failed",
                extra={"context_id": context_id},
                exc_info=True,
            )
        return None

    async def add_chat_messages(
        self,
        session_id: str,
        messages: list[dict],
        force_extract: bool = False,
    ) -> dict[str, Any]:
        """Save chat messages to trigger memory extraction.

        Args:
            session_id: Session ID from get_or_create_session
            messages: List of message dicts with 'role' and 'content'
            force_extract: Force memory generation regardless of threshold

        Returns:
            AddChatMessagesResponse dict with:
            - success: Boolean indicating if operation succeeded
            - createdCount: Number of messages created
            - memoryGenerationTriggered: Whether memory extraction was triggered
            - messagesSinceLastGeneration: Counter for threshold tracking

        Raises:
            Exception: If the request fails
        """
        try:
            logger.debug("add_chat_messages message in request: %s", messages)
            response = await self._make_request(
                "POST",
                f"{SESSION_BASE_PATH}({session_id})/addChatMessages",
                json={
                    "messages": messages,
                    "forceExtract": force_extract,
                },
            )
            logger.info(
                "Saved %d messages to Agent Memory session: %s",
                len(messages),
                session_id,
            )
            logger.info("add_chat_messages response: %s", response)
            self._session_cache.invalidate(session_id)
            return response
        except Exception as e:
            logger.error("Failed to save messages to Agent Memory: %s", e)
            raise

    async def get_session(
        self,
        session_id: str,
    ) -> dict[str, Any]:
        """Retrieve session details.

        Args:
            session_id: Session identifier

        Returns:
            Session object with metadata and memory tracking fields

        Raises:
            Exception: If request fails
        """
        try:
            cached = self._session_cache.get(session_id)
            if cached is not None:
                return cached

            response = await self._make_request(
                "GET",
                f"{SESSION_BASE_PATH}({session_id})",
            )
            logger.info("get_session response: %s", response)
            logger.info("Retrieved session: %s", session_id)
            self._session_cache.put(session_id, response)
            return response
        except Exception as e:
            logger.error("Failed to get session: %s", e)
            raise

    async def update_session(
        self,
        session_id: str,
        metadata: dict | None = None,
    ) -> dict[str, Any]:
        """Update session metadata.

        Args:
            session_id: Session identifier
            metadata: Optional metadata to update

        Returns:
            Updated session object

        Raises:
            Exception: If request fails
        """
        # Build request body
        payload = {}

        # Update metadata - must be JSON string per OData spec
        if metadata is not None:
            payload["metadata"] = json.dumps(metadata)

        try:
            response = await self._make_request(
                "PATCH",
                f"{SESSION_BASE_PATH}({session_id})",
                json=payload,
            )
            logger.info("update_session response: %s", response)
            logger.info("Updated session: %s", session_id)
            self._session_cache.put(session_id, response)
            return response
        except Exception as e:
            logger.error("Failed to update session: %s", e)
            raise

    async def delete_session(
        self,
        session_id: str,
    ) -> bool:
        """Delete session permanently.

        Args:
            session_id: Session identifier

        Returns:
            True if successful

        Raises:
            Exception: If deletion fails
        """
        try:
            await self._make_request("DELETE", f"{SESSION_BASE_PATH}({session_id})")

            # Remove from in-memory cache if exists
            context_ids_to_remove = [
                ctx_id
                for ctx_id, sess_id in self._session_map.items()
                if sess_id == session_id
            ]
            for ctx_id in context_ids_to_remove:
                del self._session_map[ctx_id]

            self._session_cache.invalidate(session_id)

            logger.info("Deleted session: %s", session_id)
            return True
        except Exception as e:
            logger.error("Failed to delete session: %s", e)
            raise

    async def list_sessions(
        self,
        agent_id: str | None = None,
        invoker_id: str | None = None,
        limit: int = 10,
        offset: int = 0,
        order_by: str = "createdAt desc",
        count: bool = True,
    ) -> dict[str, Any]:
        """List sessions with filtering, pagination, and sorting.

        Args:
            agent_id: Filter by agent identifier (optional)
            invoker_id: Filter by invoker/user identifier (optional)
            limit: Maximum number of sessions to return (default: 10)
            offset: Number of sessions to skip for pagination (default: 0)
            order_by: Sort field and direction (default: "createdAt desc")
            count: Include total count in response (default: True)

        Returns:
            Simplified dict:
            {
                "sessions": [...],    # Array of session objects
                "total": 100          # Total count (if count=True, else None)
            }

        Raises:
            Exception: If request fails
        """
        try:
            # Build OData filter
            filters = []
            if agent_id:
                safe_agent_id = agent_id.replace("'", "''")
                filters.append(f"agentId eq '{safe_agent_id}'")
            if invoker_id:
                safe_invoker_id = invoker_id.replace("'", "''")
                filters.append(f"invokerId eq '{safe_invoker_id}'")

            # Build query parameters
            params = []
            if filters:
                params.append(f"$filter={' and '.join(filters)}")
            params.append(f"$top={limit}")
            params.append(f"$skip={offset}")
            params.append(f"$orderby={order_by}")
            if count:
                params.append("$count=true")

            # Construct endpoint URL
            endpoint = f"{SESSION_BASE_PATH}?{'&'.join(params)}"

            logger.info(
                "Listing sessions (agent: %s, invoker: %s, limit: %d, offset: %d)",
                agent_id or "any",
                invoker_id or "any",
                limit,
                offset,
            )

            response = await self._make_request("GET", endpoint)

            sessions = response.get("value", [])

            logger.info(
                "Retrieved %d sessions (total: %s)",
                len(sessions),
                response.get("@odata.count", "not requested")
                if count
                else "not requested",
            )

            # Return simplified structure without OData metadata
            result = {"sessions": sessions}
            if count:
                result["total"] = response.get("@odata.count", None)

            return result
        except Exception as e:
            logger.error("Failed to list sessions: %s", e)
            raise

    async def get_chat_history(
        self,
        session_id: str,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict]:
        """Get chat history for a session via OData navigation property.

        Args:
            session_id: Session identifier
            limit: Maximum messages to return (default: 50)
            offset: Pagination offset (default: 0)

        Returns:
            List of chat message dicts with 'role', 'content', etc.

        Raises:
            Exception: If request fails
        """
        try:
            response = await self._make_request(
                "GET",
                f"{SESSION_BASE_PATH}({session_id})/chatHistory?$top={limit}&$skip={offset}&$orderby=createdAt asc",
            )
            logger.info("get_chat_history response: %s", response)

            messages = response.get("value", [])
            logger.info(
                "Retrieved %d chat messages for session: %s", len(messages), session_id
            )
            return messages
        except Exception as e:
            logger.error("Failed to get chat history: %s", e)
            raise
