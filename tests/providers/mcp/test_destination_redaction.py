"""Phase C — H5 + H6 regression.

`destination.py` previously embedded raw response bodies into
``RuntimeError`` messages:
- L100-102: ``RuntimeError("OAuth response missing 'access_token': "
  + str(payload)[:200])``  → can carry partial credential strings
- L122-125: ``RuntimeError(f"Failed to get destination: "
  f"{response.status_code} - {response.text}")`` → can carry JWT
  fragments or internal URLs from BTP Destination Service 5xx responses

Pin the new contract: error messages disclose status code / shape only.
Body details belong in DEBUG / WARNING logs, not in raised exceptions.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

from app.providers.mcp.destination import (
    DestinationBinding,
    fetch_destination_config,
    fetch_destination_service_token,
)


def _make_binding() -> DestinationBinding:
    return DestinationBinding(
        clientid="cid",
        clientsecret="csecret",
        url="https://auth.example.com",
        uri="https://dest.example.com",
    )


class TestOauthMissingTokenErrorIsRedacted:
    def test_runtime_error_does_not_include_payload_values(self) -> None:
        binding = _make_binding()
        # Payload deliberately contains a value that simulates a partial
        # leaked credential ("eyJ..." JWT prefix) and an internal URL.
        leaky_payload = {
            "error": "invalid_client",
            "error_description": "Authentication failed for client_id=secret-cid-123",
            "internal_url": "https://internal.btp/auth",
        }
        mock_response = type(
            "Resp",
            (),
            {
                "json": lambda self: leaky_payload,
                "raise_for_status": lambda self: None,
            },
        )()

        with patch("app.providers.mcp.destination.httpx") as mock_httpx:
            mock_client = mock_httpx.Client.return_value.__enter__.return_value
            mock_client.post.return_value = mock_response

            with pytest.raises(RuntimeError) as exc_info:
                fetch_destination_service_token(binding)

        message = str(exc_info.value)
        assert "access_token" in message  # we still say WHAT failed
        assert "secret-cid-123" not in message
        assert "invalid_client" not in message
        assert "internal.btp" not in message


class TestDestinationFetchHttpErrorIsRedacted:
    def test_runtime_error_does_not_include_response_text(self) -> None:
        binding = _make_binding()
        # Body simulates a leaky 5xx response carrying a JWT fragment
        # and an internal stack trace.
        leaky_body = (
            "Internal server error: token=eyJhbGciOiJSUzI1NiJ9.body.sig "
            "at com.sap.btp.destination.Resolver.line:482"
        )
        mock_response = type(
            "Resp",
            (),
            {
                "is_success": False,
                "status_code": 502,
                "text": leaky_body,
            },
        )()

        with patch("app.providers.mcp.destination.httpx") as mock_httpx:
            mock_client = mock_httpx.Client.return_value.__enter__.return_value
            mock_client.get.return_value = mock_response

            with pytest.raises(RuntimeError) as exc_info:
                fetch_destination_config("MCP_HUB", binding, "dest-tok")

        message = str(exc_info.value)
        assert "502" in message  # status code retained for debuggability
        assert "MCP_HUB" in message  # destination name retained
        assert "eyJhbGciOiJSUzI1NiJ9" not in message
        assert "com.sap.btp.destination.Resolver" not in message
        assert leaky_body not in message
