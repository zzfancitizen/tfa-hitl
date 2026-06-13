from __future__ import annotations

import logging
import unittest.mock
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.common.utils.destination import (
    DestinationResolveError,
    ResolvedDestination,
    StaticDestinationResolver,
)
from app.proposal.backend import ProposalBackend
from app.proposal.utils.odata_backend import ODataProposalBackend


@pytest.fixture
def resolver() -> StaticDestinationResolver:
    return StaticDestinationResolver(
        url="http://proxy.local",
        headers={"X-Destination-Name": "ER1_001"},
    )


@pytest.fixture
def backend(resolver: StaticDestinationResolver) -> ODataProposalBackend:
    return ODataProposalBackend(destination_resolver=resolver)


def _build_odata_response(results: list[dict[str, object]]) -> dict[str, object]:
    return {"d": {"results": results}}


def _make_success_response(results: list[dict[str, object]]) -> MagicMock:
    response = MagicMock()
    response.status_code = 200
    response.json.return_value = _build_odata_response(results)
    return response


def _make_error_response(
    status_code: int, error_message: str = "Something went wrong"
) -> MagicMock:
    response = MagicMock()
    response.status_code = status_code
    response.text = f'{{"error":{{"message":{{"value":"{error_message}"}}}}}}'
    response.json.return_value = {"error": {"message": {"value": error_message}}}
    return response


class TestODataProposalBackendProtocol:
    def test_implements_proposal_backend(self, backend: ODataProposalBackend) -> None:
        assert isinstance(backend, ProposalBackend)


class TestFetchDealsAmountIncrease:
    @pytest.mark.asyncio
    async def test_success_returns_deals(self, backend: ODataProposalBackend) -> None:
        raw_deal = {
            "CompanyCode": "1000",
            "CompanyCodeName": "Test Corp",
            "FinancialTransaction": "FT-001",
            "Counterparty": "BP-100",
            "BusinessPartnerName": "Bank AG",
            "TermStartDate": "/Date(1672531200000)/",
            "TermEndDate": "/Date(1703980800000)/",
            "ConditionPercentageRate": "3.50",
            "InterestMarkupMarkdownValue": "",
            "InterestReference": "",
            "FinTransEstimatedInterestRate": "3.50",
            "FinConditionInterestCategory": "02",
            "FinCndnInterestCategoryName": "Fixed Rate",
            "AmountInTransactionCurrency": "1000000.00",
            "FinTransFlowNomAmtCrcy": "EUR",
        }
        mock_response = _make_success_response([raw_deal])

        with patch("app.proposal.utils.odata_backend.httpx.AsyncClient") as mock_cls:
            mock_client = AsyncMock()
            mock_client.get.return_value = mock_response
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            result = await backend.fetch_deals(
                case="amount_increase",
                company_code="1000",
                product_type="FD",
                currency_code="EUR",
                payment_date="2026-03-15",
                key_date="2026-03-10",
            )

        assert "amountIncreaseDeals" in result
        assert len(result["amountIncreaseDeals"]) == 1
        assert result["amountIncreaseDeals"][0]["companyCode"] == "1000"
        assert result["amountIncreaseDeals"][0]["item"] == 1
        assert result["amountIncreaseDeals"][0]["estimatedInterestRate"] == "3.50"
        assert result["amountIncreaseDeals"][0]["interestCategory"] == "02"


class TestFetchDealsUnsupportedCases:
    @pytest.mark.asyncio
    async def test_premature_returns_transformed_deals(
        self, backend: ODataProposalBackend
    ) -> None:
        raw_deal = {
            "CompanyCode": "1000",
            "CompanyCodeName": "Test Corp",
            "FinancialTransaction": "FT-001",
            "Counterparty": "BP-100",
            "BusinessPartnerName": "Bank AG",
            "TermStartDate": "/Date(1672531200000)/",  # 2023-01-01
            "TermEndDate": "/Date(1830211200000)/",  # 2027-12-31
            "ConditionPercentageRate": "3.50",
            "InterestMarkupMarkdownValue": "",
            "InterestReference": "",
            "FinTransEstimatedInterestRate": "3.50",
            "FinConditionInterestCategory": "02",
            "FinCndnInterestCategoryName": "Fixed Rate",
            "AmountInTransactionCurrency": "1000000.00",
            "FinTransFlowNomAmtCrcy": "EUR",
        }
        mock_response = _make_success_response([raw_deal])

        with patch("app.proposal.utils.odata_backend.httpx.AsyncClient") as mock_cls:
            mock_client = AsyncMock()
            mock_client.get.return_value = mock_response
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            result = await backend.fetch_deals(
                case="premature",
                company_code="1000",
                product_type="FD",
                currency_code="EUR",
                payment_date="2026-03-15",
                key_date="2026-03-10",
            )

        assert "prematureDeals" in result
        assert len(result["prematureDeals"]) == 1
        assert result["prematureDeals"][0]["companyCode"] == "1000"


class TestFetchDealsApiError:
    @pytest.mark.asyncio
    async def test_non_200_raises_odata_fetch_error(
        self, backend: ODataProposalBackend
    ) -> None:
        from app.providers.odata.errors import ODataFetchError

        mock_response = _make_error_response(500, "Internal Server Error")

        with patch("app.proposal.utils.odata_backend.httpx.AsyncClient") as mock_cls:
            mock_client = AsyncMock()
            mock_client.get.return_value = mock_response
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            with pytest.raises(ODataFetchError) as exc_info:
                await backend.fetch_deals(
                    case="amount_increase",
                    company_code="1000",
                    product_type="FD",
                    currency_code="EUR",
                    payment_date="2026-03-15",
                    key_date="2026-03-10",
                )

        assert exc_info.value.http_status == 500


class TestFetchDealsHeaders:
    @pytest.mark.asyncio
    async def test_passes_proxy_headers(self, backend: ODataProposalBackend) -> None:
        mock_response = _make_success_response([])

        with patch("app.proposal.utils.odata_backend.httpx.AsyncClient") as mock_cls:
            mock_client = AsyncMock()
            mock_client.get.return_value = mock_response
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await backend.fetch_deals(
                case="amount_increase",
                company_code="1000",
                product_type="FD",
                currency_code="EUR",
                payment_date="2026-03-15",
                key_date="2026-03-10",
            )

        call_kwargs = mock_client.get.call_args
        headers = call_kwargs.kwargs.get("headers", {})
        assert headers["X-Destination-Name"] == "ER1_001"
        assert headers["Accept"] == "application/json"

    @pytest.mark.asyncio
    async def test_uses_correct_destination_name(self) -> None:
        mock_resolver = MagicMock()
        mock_resolver.resolve.return_value = ResolvedDestination(
            url="http://proxy.local",
            headers={"X-Destination-Name": "ER1_001"},
        )
        backend = ODataProposalBackend(destination_resolver=mock_resolver)
        mock_response = _make_success_response([])

        with patch("app.proposal.utils.odata_backend.httpx.AsyncClient") as mock_cls:
            mock_client = AsyncMock()
            mock_client.get.return_value = mock_response
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await backend.fetch_deals(
                case="amount_increase",
                company_code="1000",
                product_type="FD",
                currency_code="EUR",
                payment_date="2026-03-15",
                key_date="2026-03-10",
            )

        mock_resolver.resolve.assert_called_once_with("ER1_001")


class TestFetchDealsDestinationNameFromEnv:
    @pytest.mark.asyncio
    async def test_uses_env_destination_name_when_set(self) -> None:
        mock_resolver = MagicMock()
        mock_resolver.resolve.return_value = ResolvedDestination(
            url="http://proxy.local",
            headers={},
        )
        backend = ODataProposalBackend(destination_resolver=mock_resolver)
        mock_response = _make_success_response([])

        with (
            patch.dict("os.environ", {"ODATA_DESTINATION": "cc3-708-trm"}),
            patch("app.proposal.utils.odata_backend.httpx.AsyncClient") as mock_cls,
        ):
            mock_client = AsyncMock()
            mock_client.get.return_value = mock_response
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await backend.fetch_deals(
                case="amount_increase",
                company_code="1000",
                product_type="FD",
                currency_code="EUR",
                payment_date="2026-03-15",
                key_date="2026-03-10",
            )

        mock_resolver.resolve.assert_called_once_with("cc3-708-trm")

    @pytest.mark.asyncio
    async def test_defaults_to_er1_001_when_env_not_set(self) -> None:
        mock_resolver = MagicMock()
        mock_resolver.resolve.return_value = ResolvedDestination(
            url="http://proxy.local",
            headers={},
        )
        backend = ODataProposalBackend(destination_resolver=mock_resolver)
        mock_response = _make_success_response([])

        with (
            patch.dict("os.environ", {}, clear=True),
            patch("app.proposal.utils.odata_backend.httpx.AsyncClient") as mock_cls,
        ):
            mock_client = AsyncMock()
            mock_client.get.return_value = mock_response
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await backend.fetch_deals(
                case="amount_increase",
                company_code="1000",
                product_type="FD",
                currency_code="EUR",
                payment_date="2026-03-15",
                key_date="2026-03-10",
            )

        mock_resolver.resolve.assert_called_once_with("ER1_001")


class TestFetchDealsDestinationError:
    @pytest.mark.asyncio
    async def test_destination_error_raises_odata_fetch_error(self) -> None:
        from app.providers.odata.errors import ODataFetchError

        mock_resolver = MagicMock()
        mock_resolver.resolve.side_effect = DestinationResolveError(
            "destination 'ER1_001' not found"
        )
        backend = ODataProposalBackend(destination_resolver=mock_resolver)

        with pytest.raises(ODataFetchError, match="destination error"):
            await backend.fetch_deals(
                case="amount_increase",
                company_code="1000",
                product_type="FD",
                currency_code="EUR",
                payment_date="2026-03-15",
                key_date="2026-03-10",
            )


class TestFetchDealsSslSkip:
    @pytest.mark.asyncio
    async def test_skip_ssl_when_env_set(self, backend: ODataProposalBackend) -> None:
        mock_response = _make_success_response([])

        with (
            patch.dict("os.environ", {"SAP_ODATA_SKIP_SSL": "true"}),
            patch("app.proposal.utils.odata_backend.httpx.AsyncClient") as mock_cls,
        ):
            mock_client = AsyncMock()
            mock_client.get.return_value = mock_response
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await backend.fetch_deals(
                case="amount_increase",
                company_code="1000",
                product_type="FD",
                currency_code="EUR",
                payment_date="2026-03-15",
                key_date="2026-03-10",
            )

        assert mock_cls.call_count == 1
        for call in mock_cls.call_args_list:
            assert call == unittest.mock.call(verify=False)

    @pytest.mark.asyncio
    async def test_ssl_verified_by_default(self, backend: ODataProposalBackend) -> None:
        mock_response = _make_success_response([])

        with (
            patch.dict("os.environ", {}, clear=False),
            patch("app.proposal.utils.odata_backend.httpx.AsyncClient") as mock_cls,
        ):
            mock_client = AsyncMock()
            mock_client.get.return_value = mock_response
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await backend.fetch_deals(
                case="amount_increase",
                company_code="1000",
                product_type="FD",
                currency_code="EUR",
                payment_date="2026-03-15",
                key_date="2026-03-10",
            )

        assert mock_cls.call_count == 1
        for call in mock_cls.call_args_list:
            assert call == unittest.mock.call()


class TestODataVersionDispatch:
    @pytest.mark.asyncio
    async def test_v2_uses_json_accept_header(
        self, backend: ODataProposalBackend
    ) -> None:
        mock_response = _make_success_response([])

        with patch("app.proposal.utils.odata_backend.httpx.AsyncClient") as mock_cls:
            mock_client = AsyncMock()
            mock_client.get.return_value = mock_response
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await backend.fetch_deals(
                case="amount_increase",
                company_code="1000",
                product_type="FD",
                currency_code="EUR",
                payment_date="2026-03-15",
                key_date="2026-03-10",
            )

        headers = mock_client.get.call_args.kwargs["headers"]
        assert headers["Accept"] == "application/json"

    @pytest.mark.asyncio
    async def test_amount_increase_makes_single_http_call(
        self, backend: ODataProposalBackend
    ) -> None:
        mock_response = _make_success_response([])

        with patch("app.proposal.utils.odata_backend.httpx.AsyncClient") as mock_cls:
            mock_client = AsyncMock()
            mock_client.get.return_value = mock_response
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await backend.fetch_deals(
                case="amount_increase",
                company_code="1000",
                product_type="FD",
                currency_code="EUR",
                payment_date="2026-03-15",
                key_date="2026-03-10",
            )

        assert mock_client.get.call_count == 1

    @pytest.mark.asyncio
    async def test_premature_makes_single_http_call(
        self, backend: ODataProposalBackend
    ) -> None:
        mock_response = _make_success_response([])

        with patch("app.proposal.utils.odata_backend.httpx.AsyncClient") as mock_cls:
            mock_client = AsyncMock()
            mock_client.get.return_value = mock_response
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            await backend.fetch_deals(
                case="premature",
                company_code="1000",
                product_type="FD",
                currency_code="EUR",
                payment_date="2026-03-15",
                key_date="2026-03-10",
            )

        assert mock_client.get.call_count == 1


class TestHttpRequestLogging:
    @pytest.mark.asyncio
    async def test_logs_request_details(
        self, backend: ODataProposalBackend, caplog: pytest.LogCaptureFixture
    ) -> None:
        mock_response = _make_success_response([])
        mock_response.status_code = 200
        mock_response.headers = {"content-type": "application/json"}

        with patch("app.proposal.utils.odata_backend.httpx.AsyncClient") as mock_cls:
            mock_client = AsyncMock()
            mock_client.get.return_value = mock_response
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            with caplog.at_level(
                logging.DEBUG, logger="app.proposal.utils.odata_backend"
            ):
                await backend.fetch_deals(
                    case="amount_increase",
                    company_code="1000",
                    product_type="FD",
                    currency_code="EUR",
                    payment_date="2026-03-15",
                    key_date="2026-03-10",
                )

        request_log = next(
            (r for r in caplog.records if r.message == "odata.http_request"), None
        )
        assert request_log is not None, "expected odata.http_request log record"
        assert request_log.method == "GET"  # type: ignore[attr-defined]
        assert "proxy.local" in request_log.url  # type: ignore[attr-defined]
        assert "Accept" in request_log.headers  # type: ignore[attr-defined]

    @pytest.mark.asyncio
    async def test_logs_response_details_on_success(
        self, backend: ODataProposalBackend, caplog: pytest.LogCaptureFixture
    ) -> None:
        mock_response = _make_success_response([])
        mock_response.status_code = 200
        mock_response.headers = {"content-type": "application/json"}
        mock_response.text = '{"d":{"results":[]}}'
        mock_response.elapsed = MagicMock()
        mock_response.elapsed.total_seconds.return_value = 0.35

        with patch("app.proposal.utils.odata_backend.httpx.AsyncClient") as mock_cls:
            mock_client = AsyncMock()
            mock_client.get.return_value = mock_response
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            with caplog.at_level(
                logging.DEBUG, logger="app.proposal.utils.odata_backend"
            ):
                await backend.fetch_deals(
                    case="amount_increase",
                    company_code="1000",
                    product_type="FD",
                    currency_code="EUR",
                    payment_date="2026-03-15",
                    key_date="2026-03-10",
                )

        response_log = next(
            (r for r in caplog.records if r.message == "odata.http_response"), None
        )
        assert response_log is not None, "expected odata.http_response log record"
        assert response_log.status_code == 200  # type: ignore[attr-defined]
        assert response_log.elapsed_seconds == 0.35  # type: ignore[attr-defined]

    @pytest.mark.asyncio
    async def test_logs_error_details_on_api_failure(
        self, backend: ODataProposalBackend, caplog: pytest.LogCaptureFixture
    ) -> None:
        from app.providers.odata.errors import ODataFetchError

        mock_response = _make_error_response(500, "Internal Server Error")
        mock_response.headers = {"content-type": "application/json"}
        mock_response.text = '{"error":{"message":{"value":"Internal Server Error"}}}'
        mock_response.elapsed = MagicMock()
        mock_response.elapsed.total_seconds.return_value = 1.2

        with patch("app.proposal.utils.odata_backend.httpx.AsyncClient") as mock_cls:
            mock_client = AsyncMock()
            mock_client.get.return_value = mock_response
            mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

            with (
                caplog.at_level(
                    logging.DEBUG, logger="app.proposal.utils.odata_backend"
                ),
                pytest.raises(ODataFetchError),
            ):
                await backend.fetch_deals(
                    case="amount_increase",
                    company_code="1000",
                    product_type="FD",
                    currency_code="EUR",
                    payment_date="2026-03-15",
                    key_date="2026-03-10",
                )

        error_log = next(
            (r for r in caplog.records if r.message == "odata.api_error"), None
        )
        assert error_log is not None, "expected odata.api_error log record on error"
        assert error_log.status_code == 500  # type: ignore[attr-defined]
