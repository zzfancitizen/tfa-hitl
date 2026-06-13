from __future__ import annotations

import asyncio
import logging
import os
from datetime import date

import httpx

from app.common.utils.destination import (
    DestinationResolveError,
    DestinationResolver,
    ResolvedDestination,
)
from app.changer.utils.odata import (
    INSTRUMENT_BASE_PATH,
    build_change_main_flow_body,
    build_change_main_flow_path,
    build_fetch_instrument_details_path,
    build_fetch_transaction_manage_path,
    build_terminate_instrument_body,
    build_terminate_instrument_path,
)
from app.providers.odata.errors import ODataChangeError, ODataFetchError
from app.changer.utils.odata_csrf import csrf_post
from app.changer.utils.odata_transform import (
    merge_instrument_details,
    transform_instrument_details,
    transform_transaction_manage_details,
)
from app.providers.odata.http_helpers import (
    DEFAULT_DESTINATION_NAME as _DEFAULT_DESTINATION_NAME,
    REQUEST_TIMEOUT as _REQUEST_TIMEOUT,
    extract_odata_error as _extract_odata_error,
    redact_headers as _redact_headers,
)

logger = logging.getLogger(__name__)

_ACCEPT_HEADER = "application/json;odata.metadata=minimal"
_ACCEPT_HEADER_V2 = "application/json"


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
    elapsed = (
        response.elapsed.total_seconds()
        if hasattr(response, "elapsed") and response.elapsed
        else 0.0
    )
    logger.debug(
        "odata.http_response",
        extra={
            "status_code": response.status_code,
            "elapsed_seconds": elapsed,
            "response_headers": dict(response.headers)
            if hasattr(response, "headers")
            else {},
            "response_body": response.text[:2000] if hasattr(response, "text") else "",
        },
    )


class ODataChangerBackend:
    def __init__(self, *, destination_resolver: DestinationResolver) -> None:
        self._resolver = destination_resolver

    def _destination_name(self) -> str:
        return os.environ.get("ODATA_DESTINATION", _DEFAULT_DESTINATION_NAME)

    def _skip_ssl(self) -> bool:
        return os.environ.get("SAP_ODATA_SKIP_SSL", "").lower() == "true"

    def _client_kwargs(self) -> dict[str, object]:
        return {"verify": False} if self._skip_ssl() else {}

    async def fetch_instrument_details(
        self,
        *,
        company_code: str,
        financial_transaction: str,
        key_date: str = "",
    ) -> list[dict[str, str]]:
        try:
            dest = self._resolver.resolve(self._destination_name())
        except DestinationResolveError as exc:
            raise ODataFetchError(f"destination error: {exc}") from exc

        effective_key_date = key_date if key_date else date.today().isoformat()

        v4_results, v2_results = await asyncio.gather(
            self._fetch_v4_instrument(dest, company_code, financial_transaction),
            self._fetch_v2_transaction_manage(
                dest, company_code, financial_transaction, effective_key_date
            ),
        )
        return merge_instrument_details(v4_results, v2_results)

    async def _fetch_v4_instrument(
        self,
        dest: ResolvedDestination,
        company_code: str,
        financial_transaction: str,
    ) -> list[dict[str, str]]:
        path = build_fetch_instrument_details_path(
            company_code=company_code,
            financial_transaction=financial_transaction,
        )
        headers = {**dest.headers, "Accept": _ACCEPT_HEADER}
        url = dest.url + path

        logger.info(
            "odata.fetch_v4_instrument",
            extra={"url": url, "path": path},
        )
        _log_request("GET", url, headers)

        try:
            async with httpx.AsyncClient(**self._client_kwargs()) as client:
                response = await client.get(
                    url, headers=headers, timeout=_REQUEST_TIMEOUT
                )
        except httpx.TimeoutException as exc:
            logger.error(
                "odata.timeout",
                extra={"url": url, "timeout": _REQUEST_TIMEOUT, "error": str(exc)},
            )
            raise ODataFetchError(
                f"Request timeout after {_REQUEST_TIMEOUT}s. The SAP backend may be slow or unreachable."
            ) from exc
        except httpx.ConnectError as exc:
            logger.error(
                "odata.connection_refused",
                extra={"url": url, "error": str(exc)},
            )
            raise ODataFetchError(
                "Connection refused. The SAP backend is unreachable or the destination is misconfigured."
            ) from exc
        except httpx.NetworkError as exc:
            logger.error(
                "odata.network_error",
                extra={"url": url, "error": str(exc)},
            )
            raise ODataFetchError(
                f"Network error: {exc}. Check network connectivity to the SAP backend."
            ) from exc

        _log_response(response)

        if response.status_code != 200:
            error_msg = _extract_odata_error(response)
            logger.error(
                "odata.api_error",
                extra={
                    "status_code": response.status_code,
                    "error": error_msg[:500],
                },
            )
            raise ODataFetchError(error_msg, http_status=response.status_code)

        data = response.json()
        results: list[dict[str, object]] = data["value"]
        return transform_instrument_details(results)

    async def _fetch_v2_transaction_manage(
        self,
        dest: ResolvedDestination,
        company_code: str,
        financial_transaction: str,
        key_date: str,
    ) -> list[dict[str, str]]:
        path = build_fetch_transaction_manage_path(
            company_code=company_code,
            financial_transaction=financial_transaction,
            key_date=key_date,
        )
        headers = {**dest.headers, "Accept": _ACCEPT_HEADER_V2}
        url = dest.url + path

        logger.info(
            "odata.fetch_v2_transaction_manage",
            extra={"url": url, "path": path},
        )
        _log_request("GET", url, headers)

        try:
            async with httpx.AsyncClient(**self._client_kwargs()) as client:
                response = await client.get(
                    url, headers=headers, timeout=_REQUEST_TIMEOUT
                )
        except httpx.TimeoutException as exc:
            logger.error(
                "odata.timeout",
                extra={"url": url, "timeout": _REQUEST_TIMEOUT, "error": str(exc)},
            )
            raise ODataFetchError(
                f"Request timeout after {_REQUEST_TIMEOUT}s. The SAP backend may be slow or unreachable."
            ) from exc
        except httpx.ConnectError as exc:
            logger.error(
                "odata.connection_refused",
                extra={"url": url, "error": str(exc)},
            )
            raise ODataFetchError(
                "Connection refused. The SAP backend is unreachable or the destination is misconfigured."
            ) from exc
        except httpx.NetworkError as exc:
            logger.error(
                "odata.network_error",
                extra={"url": url, "error": str(exc)},
            )
            raise ODataFetchError(
                f"Network error: {exc}. Check network connectivity to the SAP backend."
            ) from exc

        _log_response(response)

        if response.status_code != 200:
            error_msg = _extract_odata_error(response)
            logger.error(
                "odata.api_error",
                extra={
                    "status_code": response.status_code,
                    "error": error_msg[:500],
                },
            )
            raise ODataFetchError(error_msg, http_status=response.status_code)

        data = response.json()
        results: list[dict[str, object]] = data["d"]["results"]
        return transform_transaction_manage_details(results)

    async def change_amount_increase(
        self,
        *,
        case: str,
        company_code: str,
        financial_transaction: str,
        flow_type: str,
        increase_amount: str,
        currency_code: str,
        payment_date: str,
    ) -> dict[str, str]:
        try:
            dest = self._resolver.resolve(self._destination_name())
        except DestinationResolveError as exc:
            raise ODataChangeError(f"destination error: {exc}") from exc

        return await csrf_post(
            client_kwargs=self._client_kwargs(),
            base_url=dest.url,
            base_headers=dest.headers,
            csrf_path=INSTRUMENT_BASE_PATH + "?$top=0",
            post_path=build_change_main_flow_path(
                company_code=company_code,
                financial_transaction=financial_transaction,
            ),
            body=build_change_main_flow_body(
                flow_type=flow_type,
                payment_date=payment_date,
                payt_amt=increase_amount,
                currency_code=currency_code,
            ),
            operation_name="change_amount_increase",
            log_extras={"company_code": company_code, "case": case},
        )

    async def change_amount_decrease(
        self,
        *,
        case: str,
        company_code: str,
        financial_transaction: str,
        flow_type: str,
        decrease_amount: str,
        currency_code: str,
        payment_date: str,
    ) -> dict[str, str]:
        try:
            dest = self._resolver.resolve(self._destination_name())
        except DestinationResolveError as exc:
            raise ODataChangeError(f"destination error: {exc}") from exc

        return await csrf_post(
            client_kwargs=self._client_kwargs(),
            base_url=dest.url,
            base_headers=dest.headers,
            csrf_path=INSTRUMENT_BASE_PATH + "?$top=0",
            post_path=build_change_main_flow_path(
                company_code=company_code,
                financial_transaction=financial_transaction,
            ),
            body=build_change_main_flow_body(
                flow_type=flow_type,
                payment_date=payment_date,
                payt_amt=decrease_amount,
                currency_code=currency_code,
            ),
            operation_name="change_amount_decrease",
            log_extras={"company_code": company_code, "case": case},
        )

    async def terminate_instrument(
        self,
        *,
        case: str,
        company_code: str,
        financial_transaction: str,
        termination_date: str,
    ) -> dict[str, str]:
        try:
            dest = self._resolver.resolve(self._destination_name())
        except DestinationResolveError as exc:
            raise ODataChangeError(f"destination error: {exc}") from exc

        return await csrf_post(
            client_kwargs=self._client_kwargs(),
            base_url=dest.url,
            base_headers=dest.headers,
            csrf_path=INSTRUMENT_BASE_PATH + "?$top=0",
            post_path=build_terminate_instrument_path(
                company_code=company_code,
                financial_transaction=financial_transaction,
            ),
            body=build_terminate_instrument_body(
                payment_date=termination_date,
            ),
            extra_headers={"If-Match": "*"},
            success_statuses=frozenset({200, 201}),
            operation_name="terminate_instrument",
            log_extras={"company_code": company_code, "case": case},
        )
