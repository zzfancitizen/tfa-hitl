from __future__ import annotations

from unittest.mock import patch

import pytest
from starlette.testclient import TestClient
from starlette.applications import Starlette
from starlette.routing import Route

from app.agent_card import load_and_enrich_agent_card


@pytest.fixture()
def agent_card_client() -> TestClient:
    app = Starlette(
        routes=[
            Route("/agent-card", load_and_enrich_agent_card, methods=["GET"]),
        ]
    )
    return TestClient(app)


class TestLoadAndEnrichAgentCard:
    def test_returns_200(self, agent_card_client: TestClient) -> None:
        response = agent_card_client.get("/agent-card")
        assert response.status_code == 200

    def test_returns_json(self, agent_card_client: TestClient) -> None:
        response = agent_card_client.get("/agent-card")
        assert "application/json" in response.headers["content-type"]

    def test_contains_name(self, agent_card_client: TestClient) -> None:
        data = agent_card_client.get("/agent-card").json()
        assert data["name"] == "Treasury Transaction Agent"

    def test_contains_version(self, agent_card_client: TestClient) -> None:
        data = agent_card_client.get("/agent-card").json()
        assert data["version"] == "1.0.0"

    def test_contains_supported_interfaces(self, agent_card_client: TestClient) -> None:
        data = agent_card_client.get("/agent-card").json()
        assert "supportedInterfaces" in data
        assert len(data["supportedInterfaces"]) >= 1

    def test_enriches_url_from_request_host(
        self, agent_card_client: TestClient
    ) -> None:
        data = agent_card_client.get(
            "/agent-card", headers={"host": "myagent.example.com"}
        ).json()
        url = data["supportedInterfaces"][0]["url"]
        assert "myagent.example.com" in url

    def test_enriches_url_from_env_var(self, agent_card_client: TestClient) -> None:
        with patch.dict(
            "os.environ", {"AGENT_PUBLIC_URL": "https://deployed.example.com"}
        ):
            data = agent_card_client.get("/agent-card").json()
        assert data["supportedInterfaces"][0]["url"] == "https://deployed.example.com"

    def test_env_var_takes_priority_over_request_host(
        self, agent_card_client: TestClient
    ) -> None:
        with patch.dict("os.environ", {"AGENT_PUBLIC_URL": "https://from-env.com"}):
            data = agent_card_client.get(
                "/agent-card", headers={"host": "from-request.com"}
            ).json()
        assert data["supportedInterfaces"][0]["url"] == "https://from-env.com"

    def test_contains_capabilities(self, agent_card_client: TestClient) -> None:
        data = agent_card_client.get("/agent-card").json()
        caps = data["capabilities"]
        assert "streaming" in caps
        assert "pushNotifications" in caps

    def test_contains_default_input_modes(self, agent_card_client: TestClient) -> None:
        data = agent_card_client.get("/agent-card").json()
        assert "defaultInputModes" in data
        assert len(data["defaultInputModes"]) >= 1

    def test_contains_default_output_modes(self, agent_card_client: TestClient) -> None:
        data = agent_card_client.get("/agent-card").json()
        assert "defaultOutputModes" in data
        assert len(data["defaultOutputModes"]) >= 1

    def test_contains_skills(self, agent_card_client: TestClient) -> None:
        data = agent_card_client.get("/agent-card").json()
        assert "skills" in data
        assert len(data["skills"]) == 4

    def test_skills_have_required_fields(self, agent_card_client: TestClient) -> None:
        data = agent_card_client.get("/agent-card").json()
        for skill in data["skills"]:
            assert "id" in skill
            assert "name" in skill
            assert "description" in skill
            assert "tags" in skill

    def test_contains_provider(self, agent_card_client: TestClient) -> None:
        data = agent_card_client.get("/agent-card").json()
        assert "provider" in data
        assert data["provider"]["organization"] == "SAP SE"

    def test_no_unresolved_placeholders(self, agent_card_client: TestClient) -> None:
        response = agent_card_client.get("/agent-card")
        assert "{{" not in response.text
