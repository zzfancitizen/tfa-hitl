from __future__ import annotations

import logging
from collections.abc import Mapping

import httpx

from app.providers.odata.errors import ODataChangeError
from app.providers.odata.http_helpers import (
    REQUEST_TIMEOUT as _REQUEST_TIMEOUT,
    extract_odata_error as _extract_odata_error,
    redact_headers as _redact_headers,
)

logger = logging.getLogger(__name__)

_ACCEPT_HEADER = "application/json;odata.metadata=minimal"


def _log_request(method: str, url: str, headers: dict[str, str]) -> None:
    logger.debug(
        "odata.http_request",
        extra={
            "method": method,
            "url": url,
            "headers": _redact_headers(headers),
            "timeout": _REQUEST_TIMEOUT,
        },
    )


def _log_response(response: httpx.Response) -> None:
    logger.debug(
        "odata.http_response",
        extra={
            "status_code": response.status_code,
            "headers": _redact_headers(dict(response.headers)),
        },
    )


async def csrf_post(
    *,
    client_kwargs: Mapping[str, object],
    base_url: str,
    base_headers: dict[str, str],
    csrf_path: str,
    post_path: str,
    body: dict[str, object],
    extra_headers: dict[str, str] | None = None,
    success_statuses: frozenset[int] = frozenset({201}),
    operation_name: str,
    log_extras: dict[str, str] | None = None,
) -> dict[str, object]:
    csrf_url = base_url + csrf_path
    csrf_headers = {
        **base_headers,
        "x-csrf-token": "fetch",
        "Accept": _ACCEPT_HEADER,
    }

    logger.info(
        f"odata.{operation_name}.csrf",
        extra={"csrf_url": csrf_url, **(log_extras or {})},
    )
    _log_request("GET", csrf_url, csrf_headers)

    try:
        async with httpx.AsyncClient(**client_kwargs) as client:
            csrf_response = await client.get(
                csrf_url,
                headers=csrf_headers,
                timeout=_REQUEST_TIMEOUT,
            )
            _log_response(csrf_response)

            csrf_token = csrf_response.headers.get("x-csrf-token", "")
            cookie = ";".join(csrf_response.headers.get_list("set-cookie"))

            post_headers = {
                **base_headers,
                "x-csrf-token": csrf_token,
                "cookie": cookie,
                "Content-Type": "application/json",
                "Accept": _ACCEPT_HEADER,
                **(extra_headers or {}),
            }
            post_url = base_url + post_path

            logger.info(
                f"odata.{operation_name}.post",
                extra={"post_url": post_url, "body": body},
            )
            _log_request("POST", post_url, post_headers)

            response = await client.post(
                post_url,
                headers=post_headers,
                json=body,
                timeout=_REQUEST_TIMEOUT,
            )
            _log_response(response)
    except httpx.TimeoutException as exc:
        logger.error(
            "odata.timeout",
            extra={"url": csrf_url, "timeout": _REQUEST_TIMEOUT, "error": str(exc)},
        )
        raise ODataChangeError(
            f"Request timeout after {_REQUEST_TIMEOUT}s. The SAP backend may be slow or unreachable."
        ) from exc
    except httpx.ConnectError as exc:
        logger.error(
            "odata.connection_refused",
            extra={"url": csrf_url, "error": str(exc)},
        )
        raise ODataChangeError(
            "Connection refused. The SAP backend is unreachable or the destination is misconfigured."
        ) from exc
    except httpx.NetworkError as exc:
        logger.error(
            "odata.network_error",
            extra={"url": csrf_url, "error": str(exc)},
        )
        raise ODataChangeError(
            f"Network error: {exc}. Check network connectivity to the SAP backend."
        ) from exc

    if response.status_code not in success_statuses:
        error_msg = _extract_odata_error(response)
        logger.error(
            f"odata.{operation_name}_error",
            extra={
                "status_code": response.status_code,
                "error": error_msg[:500],
            },
        )
        raise ODataChangeError(error_msg, http_status=response.status_code)

    return response.json()
