from __future__ import annotations

from unittest.mock import patch

import pytest
from starlette.testclient import TestClient
from starlette.applications import Starlette

from app.ord import (
    create_ord_routes,
    inject_base_url,
)


@pytest.fixture()
def ord_client() -> TestClient:
    app = Starlette(routes=create_ord_routes())
    return TestClient(app)


class TestWellKnownOrdConfig:
    def test_returns_200(self, ord_client: TestClient) -> None:
        response = ord_client.get("/.well-known/open-resource-discovery")
        assert response.status_code == 200

    def test_returns_json_content_type(self, ord_client: TestClient) -> None:
        response = ord_client.get("/.well-known/open-resource-discovery")
        assert "application/json" in response.headers["content-type"]

    def test_contains_documents_array(self, ord_client: TestClient) -> None:
        data = ord_client.get("/.well-known/open-resource-discovery").json()
        documents = data["openResourceDiscoveryV1"]["documents"]
        assert len(documents) == 2

    def test_system_version_document_listed(self, ord_client: TestClient) -> None:
        data = ord_client.get("/.well-known/open-resource-discovery").json()
        documents = data["openResourceDiscoveryV1"]["documents"]
        urls = [d["url"] for d in documents]
        assert "/open-resource-discovery/v1/documents/system-version" in urls

    def test_system_instance_document_listed(self, ord_client: TestClient) -> None:
        data = ord_client.get("/.well-known/open-resource-discovery").json()
        documents = data["openResourceDiscoveryV1"]["documents"]
        urls = [d["url"] for d in documents]
        assert "/open-resource-discovery/v1/documents/system-instance" in urls

    def test_system_version_has_open_access(self, ord_client: TestClient) -> None:
        data = ord_client.get("/.well-known/open-resource-discovery").json()
        documents = data["openResourceDiscoveryV1"]["documents"]
        sv_doc = next(d for d in documents if d["perspective"] == "system-version")
        access_types = [s["type"] for s in sv_doc["accessStrategies"]]
        assert "open" in access_types


class TestOrdDocumentSystemVersion:
    def test_returns_200(self, ord_client: TestClient) -> None:
        response = ord_client.get(
            "/open-resource-discovery/v1/documents/system-version"
        )
        assert response.status_code == 200

    def test_no_unresolved_placeholders(self, ord_client: TestClient) -> None:
        response = ord_client.get(
            "/open-resource-discovery/v1/documents/system-version"
        )
        text = response.text
        assert "{{AGENT_NAMESPACE}}" not in text
        assert "{{AGENT_ORD_ID}}" not in text
        assert "{{AGENT_TITLE}}" not in text
        assert "{{AGENT_DESCRIPTION}}" not in text
        assert "{{AGENT_LONG_DESCRIPTION}}" not in text

    def test_base_url_injected_from_env(self, ord_client: TestClient) -> None:
        with patch.dict(
            "os.environ", {"AGENT_PUBLIC_URL": "https://my-agent.example.com"}
        ):
            data = ord_client.get(
                "/open-resource-discovery/v1/documents/system-version"
            ).json()
        assert (
            data["describedSystemInstance"]["baseUrl"] == "https://my-agent.example.com"
        )

    def test_contains_agents_section(self, ord_client: TestClient) -> None:
        data = ord_client.get(
            "/open-resource-discovery/v1/documents/system-version"
        ).json()
        assert "agents" in data
        assert len(data["agents"]) >= 1

    def test_contains_api_resources_with_a2a_protocol(
        self, ord_client: TestClient
    ) -> None:
        data = ord_client.get(
            "/open-resource-discovery/v1/documents/system-version"
        ).json()
        api_resources = data["apiResources"]
        assert any(r["apiProtocol"] == "a2a" for r in api_resources)

    def test_contains_agent_card_resource_definition(
        self, ord_client: TestClient
    ) -> None:
        data = ord_client.get(
            "/open-resource-discovery/v1/documents/system-version"
        ).json()
        api_resources = data["apiResources"]
        for resource in api_resources:
            for rd in resource.get("resourceDefinitions", []):
                if rd["type"] == "a2a-agent-card":
                    assert "/agent-card" in rd["url"]
                    return
        pytest.fail("No resourceDefinition with type 'a2a-agent-card' found")

    def test_perspective_is_system_version(self, ord_client: TestClient) -> None:
        data = ord_client.get(
            "/open-resource-discovery/v1/documents/system-version"
        ).json()
        assert data["perspective"] == "system-version"

    def test_ord_version_is_1_14(self, ord_client: TestClient) -> None:
        data = ord_client.get(
            "/open-resource-discovery/v1/documents/system-version"
        ).json()
        assert data["openResourceDiscovery"] == "1.14"


class TestOrdDocumentSystemInstance:
    def test_returns_200(self, ord_client: TestClient) -> None:
        response = ord_client.get(
            "/open-resource-discovery/v1/documents/system-instance"
        )
        assert response.status_code == 200

    def test_injects_tenant_id_from_query_param(self, ord_client: TestClient) -> None:
        data = ord_client.get(
            "/open-resource-discovery/v1/documents/system-instance?local-tenant-id=T1"
        ).json()
        assert data["describedSystemInstance"]["localId"] == "T1"

    def test_injects_tenant_id_from_header(self, ord_client: TestClient) -> None:
        data = ord_client.get(
            "/open-resource-discovery/v1/documents/system-instance",
            headers={"local-tenant-id": "T2"},
        ).json()
        assert data["describedSystemInstance"]["localId"] == "T2"

    def test_query_param_takes_priority_over_header(
        self, ord_client: TestClient
    ) -> None:
        data = ord_client.get(
            "/open-resource-discovery/v1/documents/system-instance?local-tenant-id=FROM_QUERY",
            headers={"local-tenant-id": "FROM_HEADER"},
        ).json()
        assert data["describedSystemInstance"]["localId"] == "FROM_QUERY"

    def test_empty_tenant_id_when_not_provided(self, ord_client: TestClient) -> None:
        data = ord_client.get(
            "/open-resource-discovery/v1/documents/system-instance"
        ).json()
        assert data["describedSystemInstance"]["localId"] == ""

    def test_perspective_is_system_instance(self, ord_client: TestClient) -> None:
        data = ord_client.get(
            "/open-resource-discovery/v1/documents/system-instance"
        ).json()
        assert data["perspective"] == "system-instance"

    def test_no_unresolved_placeholders(self, ord_client: TestClient) -> None:
        response = ord_client.get(
            "/open-resource-discovery/v1/documents/system-instance?local-tenant-id=X"
        )
        text = response.text
        assert "{{AGENT_NAMESPACE}}" not in text
        assert "{{AGENT_ORD_ID}}" not in text
        assert "{{LOCAL_TENANT_ID}}" not in text


class TestInjectBaseUrl:
    def test_replaces_placeholder(self) -> None:
        doc = {"describedSystemInstance": {"baseUrl": "{{AGENT_BASE_URL}}"}}
        result = inject_base_url(doc, "https://example.com")
        assert result["describedSystemInstance"]["baseUrl"] == "https://example.com"

    def test_does_not_mutate_input(self) -> None:
        doc = {"describedSystemInstance": {"baseUrl": "{{AGENT_BASE_URL}}"}}
        inject_base_url(doc, "https://example.com")
        assert doc["describedSystemInstance"]["baseUrl"] == "{{AGENT_BASE_URL}}"
