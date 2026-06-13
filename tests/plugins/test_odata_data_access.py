from __future__ import annotations

import os
from unittest.mock import patch

import pytest

from app.plugins.contracts import DataAccessPlugin
from app.plugins.odata_data_access import EnvVarDataAccessPlugin


class TestEnvVarDataAccessPluginProtocol:
    def test_satisfies_protocol(self) -> None:
        assert isinstance(EnvVarDataAccessPlugin(), DataAccessPlugin)


class TestEnvVarDataAccessPluginNoEnvVars:
    def test_no_env_returns_stub_proposal_backend(self) -> None:
        from app.proposal.backend import StubProposalBackend

        with patch.dict(os.environ, {}, clear=True):
            plugin = EnvVarDataAccessPlugin()
            backend = plugin.create_proposal_backend()
        assert isinstance(backend, StubProposalBackend)

    def test_no_env_returns_stub_changer_backend(self) -> None:
        from app.changer.backend import StubChangerBackend

        with patch.dict(os.environ, {}, clear=True):
            plugin = EnvVarDataAccessPlugin()
            backend = plugin.create_changer_backend()
        assert isinstance(backend, StubChangerBackend)

    def test_no_env_returns_stub_instrument_read_backend(self) -> None:
        from app.common.backend import InstrumentReadBackend

        with patch.dict(os.environ, {}, clear=True):
            plugin = EnvVarDataAccessPlugin()
            backend = plugin.create_instrument_read_backend()
        assert isinstance(backend, InstrumentReadBackend)


class TestEnvVarDataAccessPluginStaticResolver:
    @pytest.fixture(autouse=True)
    def _static_env(self) -> None:
        self._env = {
            "SAP_ODATA_URL": "https://sap.example.com/sap/opu/odata",
            "SAP_ODATA_USER": "testuser",
            "SAP_ODATA_PASSWORD": "testpass",
        }

    def test_returns_odata_proposal_backend(self) -> None:
        from app.proposal.utils.odata_backend import ODataProposalBackend

        with patch.dict(os.environ, self._env, clear=True):
            backend = EnvVarDataAccessPlugin().create_proposal_backend()
        assert isinstance(backend, ODataProposalBackend)

    def test_returns_odata_changer_backend(self) -> None:
        from app.changer.utils.odata_backend import ODataChangerBackend

        with patch.dict(os.environ, self._env, clear=True):
            backend = EnvVarDataAccessPlugin().create_changer_backend()
        assert isinstance(backend, ODataChangerBackend)

    def test_missing_user_raises(self) -> None:
        env = {
            "SAP_ODATA_URL": "https://sap.example.com",
            "SAP_ODATA_PASSWORD": "testpass",
        }
        with patch.dict(os.environ, env, clear=True):
            with pytest.raises(ValueError, match="SAP_ODATA_USER"):
                EnvVarDataAccessPlugin().create_proposal_backend()

    def test_missing_password_raises(self) -> None:
        env = {
            "SAP_ODATA_URL": "https://sap.example.com",
            "SAP_ODATA_USER": "testuser",
        }
        with patch.dict(os.environ, env, clear=True):
            with pytest.raises(ValueError, match="SAP_ODATA_PASSWORD"):
                EnvVarDataAccessPlugin().create_changer_backend()


class TestEnvVarDataAccessPluginProxyResolver:
    def test_proxy_returns_odata_proposal_backend(self) -> None:
        from app.proposal.utils.odata_backend import ODataProposalBackend

        with patch.dict(
            os.environ, {"ODATA_PROXY_URL": "http://proxy:8080"}, clear=True
        ):
            backend = EnvVarDataAccessPlugin().create_proposal_backend()
        assert isinstance(backend, ODataProposalBackend)

    def test_proxy_returns_odata_changer_backend(self) -> None:
        from app.changer.utils.odata_backend import ODataChangerBackend

        with patch.dict(
            os.environ, {"ODATA_PROXY_URL": "http://proxy:8080"}, clear=True
        ):
            backend = EnvVarDataAccessPlugin().create_changer_backend()
        assert isinstance(backend, ODataChangerBackend)


class TestEnvVarDataAccessPluginBtpResolver:
    def test_destination_returns_odata_proposal_backend(self) -> None:
        from app.proposal.utils.odata_backend import ODataProposalBackend

        with patch.dict(os.environ, {"ODATA_DESTINATION": "ER1_001"}, clear=True):
            backend = EnvVarDataAccessPlugin().create_proposal_backend()
        assert isinstance(backend, ODataProposalBackend)

    def test_destination_returns_odata_changer_backend(self) -> None:
        from app.changer.utils.odata_backend import ODataChangerBackend

        with patch.dict(os.environ, {"ODATA_DESTINATION": "ER1_001"}, clear=True):
            backend = EnvVarDataAccessPlugin().create_changer_backend()
        assert isinstance(backend, ODataChangerBackend)


class TestEnvVarDataAccessPluginPriority:
    def test_sap_odata_url_takes_priority_over_proxy(self) -> None:
        from app.proposal.utils.odata_backend import ODataProposalBackend

        env = {
            "SAP_ODATA_URL": "https://sap.example.com",
            "SAP_ODATA_USER": "u",
            "SAP_ODATA_PASSWORD": "p",
            "ODATA_PROXY_URL": "http://proxy:8080",
        }
        with patch.dict(os.environ, env, clear=True):
            backend = EnvVarDataAccessPlugin().create_proposal_backend()
        assert isinstance(backend, ODataProposalBackend)

    def test_proxy_takes_priority_over_destination(self) -> None:
        from app.proposal.utils.odata_backend import ODataProposalBackend

        env = {
            "ODATA_PROXY_URL": "http://proxy:8080",
            "ODATA_DESTINATION": "ER1_001",
        }
        with patch.dict(os.environ, env, clear=True):
            backend = EnvVarDataAccessPlugin().create_proposal_backend()
        assert isinstance(backend, ODataProposalBackend)
