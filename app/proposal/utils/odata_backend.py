from __future__ import annotations

import logging
import os

import httpx

from app.common.utils.destination import DestinationResolveError, DestinationResolver
from app.providers.odata.http_helpers import (
    DEFAULT_DESTINATION_NAME as _DEFAULT_DESTINATION_NAME,
    REQUEST_TIMEOUT as _REQUEST_TIMEOUT,
    extract_odata_error as _extract_odata_error,
    redact_headers as _redact_headers,
)
from app.proposal.utils.odata import (
    ODataRequest,
    ODataVersion,
)
from app.providers.odata.errors import ODataFetchError  # noqa: E402
from app.proposal.utils.odata_transform import (
    transform_odata_deals,
)

logger = logging.getLogger(__name__)


def _accept_header(version: ODataVersion) -> str:
    if version == "v4":
        return "application/json;odata.metadata=minimal"
    return "application/json"


def _extract_results(
    data: dict[str, object], version: ODataVersion
) -> list[dict[str, object]]:
    if version == "v4":
        return data["value"]  # type: ignore[return-value] -- OData v4 envelope is untyped dict
    return data["d"]["results"]  # type: ignore[index,return-value] -- OData v2 envelope is untyped dict


class ODataProposalBackend:
    def __init__(self, *, destination_resolver: DestinationResolver) -> None:
        self._resolver = destination_resolver

    async def _fetch_single(
        self,
        *,
        request: ODataRequest,
        dest_url: str,
        headers: dict[str, str],
        skip_ssl: bool,
        rate_field_map: dict[str, str],
        label: str,
    ) -> list[dict[str, str | int]]:
        url = dest_url + request.path
        accept = _accept_header(request.version)
        req_headers = {**headers, "Accept": accept}

        logger.info("odata.fetch_deals", extra={"url": url[:200], "label": label})
        logger.debug(
            "odata.http_request",
            extra={
                "method": "GET",
                "url": url,
                "headers": _redact_headers(req_headers),
                "timeout": _REQUEST_TIMEOUT,
                "label": label,
            },
        )

        client_kwargs: dict[str, object] = {"verify": False} if skip_ssl else {}

        try:
            async with httpx.AsyncClient(**client_kwargs) as client:
                response = await client.get(
                    url, headers=req_headers, timeout=_REQUEST_TIMEOUT
                )
        except httpx.TimeoutException as exc:
            logger.error(
                "odata.timeout",
                extra={"url": url[:200], "timeout": _REQUEST_TIMEOUT, "label": label},
            )
            raise ODataFetchError(
                f"Request timeout after {_REQUEST_TIMEOUT}s. The SAP backend may be slow or unreachable."
            ) from exc
        except httpx.ConnectError as exc:
            logger.error(
                "odata.connection_refused",
                extra={"url": url[:200], "label": label},
            )
            raise ODataFetchError(
                "Connection refused. The SAP backend is unreachable or the destination is misconfigured."
            ) from exc
        except httpx.NetworkError as exc:
            logger.error(
                "odata.network_error",
                extra={"url": url[:200], "label": label},
            )
            raise ODataFetchError(
                f"Network error: {exc}. Check network connectivity to the SAP backend."
            ) from exc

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
                "label": label,
            },
        )

        if response.status_code != 200:
            error_msg = _extract_odata_error(response)
            logger.error(
                "odata.api_error",
                extra={
                    "status_code": response.status_code,
                    "error": error_msg[:500],
                    "label": label,
                },
            )
            raise ODataFetchError(error_msg, http_status=response.status_code)

        data = response.json()
        results: list[dict[str, object]] = _extract_results(data, request.version)
        return transform_odata_deals(
            results, version=request.version, rate_field_map=rate_field_map
        )

    async def fetch_deals(
        self,
        *,
        case: str,
        company_code: str,
        product_type: str,
        currency_code: str,
        payment_date: str,
        key_date: str,
        transaction_type: str = "",
        counterparty: str = "",
    ) -> dict[str, list[dict[str, str | int]]]:
        if case == "rollover":
            raise ODataFetchError("rollover case is under development")

        try:
            dest = self._resolver.resolve(
                os.environ.get("ODATA_DESTINATION", _DEFAULT_DESTINATION_NAME)
            )
        except DestinationResolveError as exc:
            raise ODataFetchError(f"destination error: {exc}") from exc

        skip_ssl = os.environ.get("SAP_ODATA_SKIP_SSL", "").lower() == "true"

        common_fetch_kwargs = dict(
            dest_url=dest.url,
            headers=dict(dest.headers),
            skip_ssl=skip_ssl,
        )

        if case == "premature":
            return await self._fetch_premature(
                company_code=company_code,
                product_type=product_type,
                currency_code=currency_code,
                payment_date=payment_date,
                key_date=key_date,
                transaction_type=transaction_type,
                counterparty=counterparty,
                **common_fetch_kwargs,
            )

        return await self._fetch_amount_increase(
            company_code=company_code,
            product_type=product_type,
            currency_code=currency_code,
            payment_date=payment_date,
            key_date=key_date,
            transaction_type=transaction_type,
            counterparty=counterparty,
            **common_fetch_kwargs,
        )

    async def _fetch_amount_increase(
        self,
        *,
        company_code: str,
        product_type: str,
        currency_code: str,
        payment_date: str,
        key_date: str,
        transaction_type: str,
        counterparty: str,
        dest_url: str,
        headers: dict[str, str],
        skip_ssl: bool,
    ) -> dict[str, list[dict[str, str | int]]]:
        from app.proposal.utils.odata import build_amount_increase_path
        from app.proposal.utils.odata_transform import RATE_FIELD_MAP

        try:
            request = build_amount_increase_path(
                company_code=company_code,
                product_type=product_type,
                currency_code=currency_code,
                payment_date=payment_date,
                key_date=key_date,
                transaction_type=transaction_type,
                counterparty=counterparty,
            )
        except ValueError as exc:
            raise ODataFetchError(str(exc)) from exc

        deals = await self._fetch_single(
            request=request,
            rate_field_map=RATE_FIELD_MAP,
            label="amount_increase",
            dest_url=dest_url,
            headers=headers,
            skip_ssl=skip_ssl,
        )
        return {"amountIncreaseDeals": deals}

    async def _fetch_premature(
        self,
        *,
        company_code: str,
        product_type: str,
        currency_code: str,
        payment_date: str,
        key_date: str,
        transaction_type: str,
        counterparty: str,
        dest_url: str,
        headers: dict[str, str],
        skip_ssl: bool,
    ) -> dict[str, list[dict[str, str | int]]]:
        from app.proposal.utils.odata import build_premature_path
        from app.proposal.utils.odata_transform import RATE_FIELD_MAP

        try:
            request = build_premature_path(
                company_code=company_code,
                product_type=product_type,
                currency_code=currency_code,
                payment_date=payment_date,
                key_date=key_date,
                transaction_type=transaction_type,
                counterparty=counterparty,
            )
        except ValueError as exc:
            raise ODataFetchError(str(exc)) from exc

        deals = await self._fetch_single(
            request=request,
            rate_field_map=RATE_FIELD_MAP,
            label="premature",
            dest_url=dest_url,
            headers=headers,
            skip_ssl=skip_ssl,
        )
        return {"prematureDeals": deals}
