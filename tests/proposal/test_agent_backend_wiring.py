from __future__ import annotations

import base64
from unittest.mock import MagicMock, patch

import pytest

from app.proposal.backend import ProposalBackend, StubProposalBackend


@pytest.fixture(autouse=True)
def _clear_plugin_cache() -> None:
    from app.plugins.resolver import resolve_data_access_plugin, resolve_memory_plugin

    resolve_data_access_plugin.cache_clear()
    resolve_memory_plugin.cache_clear()
    yield  # type: ignore[misc]
    resolve_data_access_plugin.cache_clear()
    resolve_memory_plugin.cache_clear()


class TestAgentBackendWiring:
    @patch.dict(
        "os.environ",
        {
            "ODATA_DESTINATION": "",
            "ODATA_PROXY_URL": "",
            "SAP_ODATA_URL": "",
        },
    )
    def test_uses_stub_when_no_env(self) -> None:
        from app.proposal.agent import ProposalAgent

        agent = ProposalAgent()

        assert isinstance(agent.backend, StubProposalBackend)

    @patch.dict("os.environ", {"ODATA_DESTINATION": "my-instance"})
    def test_uses_odata_when_env_set(self) -> None:
        with patch(
            "app.common.utils.destination.BtpDestinationResolver"
        ) as mock_resolver_cls:
            from app.proposal.agent import ProposalAgent

            agent = ProposalAgent()

        from app.proposal.utils.odata_backend import ODataProposalBackend

        assert isinstance(agent.backend, ODataProposalBackend)
        mock_resolver_cls.assert_called_once_with(instance="my-instance")

    def test_injected_backend_takes_priority(self) -> None:
        mock_backend = MagicMock(spec=ProposalBackend)

        from app.proposal.agent import ProposalAgent

        agent = ProposalAgent(backend=mock_backend)

        assert agent.backend is mock_backend


class TestTransparentProxyBackendWiring:
    @patch.dict("os.environ", {"ODATA_PROXY_URL": "http://proxy.local"})
    def test_uses_proxy_resolver_when_env_set(self) -> None:
        from app.proposal.agent import ProposalAgent

        agent = ProposalAgent()

        from app.proposal.utils.odata_backend import ODataProposalBackend

        assert isinstance(agent.backend, ODataProposalBackend)
        resolved = agent.backend._resolver.resolve("ER1_001")
        assert resolved.url == "http://proxy.local"
        assert resolved.headers == {"X-Destination-Name": "ER1_001"}

    @patch.dict(
        "os.environ",
        {"ODATA_PROXY_URL": "http://proxy.local", "ODATA_DESTINATION": "my-instance"},
    )
    def test_proxy_takes_priority_over_btp(self) -> None:
        with patch(
            "app.common.utils.destination.BtpDestinationResolver"
        ) as mock_resolver_cls:
            from app.proposal.agent import ProposalAgent

            agent = ProposalAgent()

        mock_resolver_cls.assert_not_called()
        from app.proposal.utils.odata_backend import ODataProposalBackend

        assert isinstance(agent.backend, ODataProposalBackend)

    @patch.dict(
        "os.environ",
        {
            "SAP_ODATA_URL": "https://direct.example.com",
            "SAP_ODATA_USER": "u",
            "SAP_ODATA_PASSWORD": "p",
            "ODATA_PROXY_URL": "http://proxy.local",
        },
    )
    def test_basic_auth_takes_priority_over_proxy(self) -> None:
        from app.proposal.agent import ProposalAgent

        agent = ProposalAgent()

        resolved = agent.backend._resolver.resolve("X")
        assert resolved.url == "https://direct.example.com"


class TestBasicAuthBackendWiring:
    @patch.dict(
        "os.environ",
        {
            "SAP_ODATA_URL": "https://er1-001.example.sap.com",
            "SAP_ODATA_USER": "testuser",
            "SAP_ODATA_PASSWORD": "testpass",
        },
        clear=True,
    )
    def test_uses_basic_auth_when_odata_url_set(self) -> None:
        from app.proposal.agent import ProposalAgent

        agent = ProposalAgent()

        from app.proposal.utils.odata_backend import ODataProposalBackend

        assert isinstance(agent.backend, ODataProposalBackend)
        resolved = agent.backend._resolver.resolve("ER1_001")
        assert resolved.url == "https://er1-001.example.sap.com"
        expected_token = base64.b64encode(b"testuser:testpass").decode()
        assert resolved.headers == {"Authorization": f"Basic {expected_token}"}

    @patch.dict(
        "os.environ",
        {
            "SAP_ODATA_URL": "https://er1-001.example.sap.com",
            "SAP_ODATA_USER": "testuser",
            "SAP_ODATA_PASSWORD": "testpass",
            "ODATA_DESTINATION": "my-instance",
        },
        clear=True,
    )
    def test_basic_auth_takes_priority_over_btp(self) -> None:
        with patch(
            "app.common.utils.destination.BtpDestinationResolver"
        ) as mock_resolver_cls:
            from app.proposal.agent import ProposalAgent

            agent = ProposalAgent()

        mock_resolver_cls.assert_not_called()
        from app.proposal.utils.odata_backend import ODataProposalBackend

        assert isinstance(agent.backend, ODataProposalBackend)

    @pytest.mark.parametrize(
        "env,missing",
        [
            (
                {"SAP_ODATA_URL": "https://er1.example.com", "SAP_ODATA_USER": "u"},
                "SAP_ODATA_PASSWORD",
            ),
            (
                {"SAP_ODATA_URL": "https://er1.example.com", "SAP_ODATA_PASSWORD": "p"},
                "SAP_ODATA_USER",
            ),
            (
                {"SAP_ODATA_URL": "https://er1.example.com"},
                "SAP_ODATA_USER",
            ),
        ],
    )
    def test_basic_auth_raises_when_credentials_incomplete(
        self, env: dict[str, str], missing: str
    ) -> None:
        with (
            patch.dict("os.environ", env, clear=True),
            pytest.raises(ValueError, match=missing),
        ):
            from app.proposal.agent import ProposalAgent

            ProposalAgent()
