# Testing the Agent Gateway SPII

## Automated Tests

```bash
# From project root
python -m pytest tests/test_spii.py tests/test_fragment_lifecycle.py -v
```

### Test Organization

The Observer pattern naturally splits tests into two files:

| File | What it covers | What it mocks |
|------|----------------|---------------|
| `tests/test_spii.py` | SPII protocol: state machine, config exchange, validation, formation type gating | `create_fragment_client` from `services.spii_service` (only for unassign/step2 tests that trigger fragment operations) |
| `tests/test_fragment_lifecycle.py` | Fragment CRUD: IAS creation, idempotency, deletion, edge cases | `create_fragment_client` from `observers.fragment_lifecycle` |

This separation means you can run protocol tests without the SAP Cloud SDK installed, and fragment tests without standing up the full SPII endpoint.

### SPII Protocol Tests (`tests/test_spii.py`)

| Test | What it checks |
|------|----------------|
| `test_health_check` | GET /health -> 200 |
| `test_spii_assign_step1_both_initial` | Both INITIAL -> CONFIG_PENDING + oauth2ResourceIndicator config |
| `test_spii_assign_step2_config_pending_to_ready` | CONFIG_PENDING -> READY, partner_config stored correctly |
| `test_spii_unassign` | DELETING -> READY, assignment removed from store |
| `test_spii_validation_error_missing_operation` | Missing operation -> 400 |
| `test_spii_retry_from_error_state` | ERROR + CONFIG_PENDING -> CONFIG_PENDING (retry Step 1) |
| `test_spii_unsupported_formation_type` | Wrong UUID -> 400 "Unsupported formation type" |
| `test_spii_missing_facilitator_url` | No facilitatorUrl -> 400 |
| `test_spii_unassign_with_empty_strings` | Unassign with empty assignedTenant fields (real-world payload) -> 200 READY |
| `test_spii_unassign_with_populated_assigned_tenant` | Unassign with populated assignedTenant fields -> 200 READY |

### Fragment Lifecycle Tests (`tests/test_fragment_lifecycle.py`)

| Test | What it checks |
|------|----------------|
| `test_ias_fragment_created_when_none_exists` | Step 2: IAS fragment created when no matching GTID fragment exists |
| `test_ias_fragment_skipped_when_already_exists` | Step 2: IAS creation skipped when already exists |
| `test_ias_fragment_skipped_when_gtid_missing` | Step 2: All fragments skipped when receiverTenant.globalTenantId is absent |
| `test_ias_fragment_deleted_on_unassign` | Unassign: existing fragment deleted when GTID matches |
| `test_ias_fragment_delete_skipped_when_none_exists` | Unassign: delete skipped gracefully when no fragment matches |
| `test_ias_fragment_delete_skipped_when_gtid_missing_on_unassign` | Unassign: delete skipped when receiverTenant.globalTenantId absent |

### Test Fixtures

The SPII protocol tests use `autouse` fixtures to:
1. Clear `assignments_store` before each test
2. Patch env vars: `INITIATOR_MT_IAS_CLIENT_ID` and `AGENT_PUBLIC_URL`

The formation type ID is imported from `services.spii_service.SUPPORTED_FORMATION_TYPE_ID`.

## Manual Testing (curl)

### Start lightweight test server (no AI Core needed)

```bash
export INITIATOR_MT_IAS_CLIENT_ID="my-initiator-mt-ias-client-id"
export AGENT_PUBLIC_URL="http://localhost:9000"

cd app && python -c "
import uvicorn
from starlette.applications import Starlette
from api.spii import create_spii_routes
app = Starlette(routes=create_spii_routes())
uvicorn.run(app, host='0.0.0.0', port=9000)
"
```

### Step 1: INITIAL -> CONFIG_PENDING

```bash
curl -s -X PATCH http://localhost:9000/v1/tenantMappings/tenant-123 \
  -H "Content-Type: application/json" \
  -d '{
  "context": {
    "platform": "btp",
    "accountId": "test-account",
    "uclFormationId": "550e8400-e29b-41d4-a716-446655440000",
    "uclFormationName": "test-formation",
    "uclFormationTypeId": "d23d9e9a-fd1b-4dcd-b30b-01c4e86f4f8c",
    "operation": "assign",
    "operationId": "550e8400-e29b-41d4-a716-446655440001"
  },
  "receiverTenant": {
    "state": "INITIAL",
    "uclAssignmentId": "550e8400-e29b-41d4-a716-446655440003",
    "deploymentRegion": "cf-eu10",
    "applicationNamespace": "ias.initiator",
    "applicationUrl": "https://test.example.com",
    "applicationTenantId": "tenant-123",
    "uclSystemName": "test-system",
    "uclSystemTenantId": "550e8400-e29b-41d4-a716-446655440004",
    "configuration": {
      "facilitatorUrl": "https://customer-sci.accounts.ondemand.com"
    }
  },
  "assignedTenant": {
    "state": "INITIAL",
    "deploymentRegion": "cf-eu10",
    "applicationNamespace": "ias.responder",
    "applicationUrl": "https://partner.example.com",
    "applicationTenantId": "partner-tenant-456",
    "subdomain": "partner-subdomain",
    "uclSystemName": "partner-system",
    "uclSystemTenantId": "550e8400-e29b-41d4-a716-446655440005",
    "configuration": null
  }
}' | python -m json.tool
```

Expected:
```json
{
  "state": "CONFIG_PENDING",
  "configuration": {
    "credentials": {
      "outboundCommunication": {
        "oauth2ResourceIndicator": {
          "url": "http://localhost:9000/api/a2a-agent",
          "tokenServiceUrl": "https://customer-sci.accounts.ondemand.com",
          "clientId": "my-initiator-mt-ias-client-id",
          "protectedResources": ["agent-api-access"]
        }
      },
      "inboundCommunication": {
        "oauth2ResourceIndicator": {
          "clientId": "my-initiator-mt-ias-client-id",
          "protectedResources": ["sap-internal"]
        }
      }
    }
  }
}
```

### Step 2: CONFIG_PENDING -> READY

Use the same `uclAssignmentId` as Step 1:

```bash
curl -s -X PATCH http://localhost:9000/v1/tenantMappings/tenant-123 \
  -H "Content-Type: application/json" \
  -d '{
  "context": {
    "platform": "btp",
    "accountId": "test-account",
    "uclFormationId": "550e8400-e29b-41d4-a716-446655440000",
    "uclFormationName": "test-formation",
    "uclFormationTypeId": "d23d9e9a-fd1b-4dcd-b30b-01c4e86f4f8c",
    "operation": "assign",
    "operationId": "550e8400-e29b-41d4-a716-446655440002"
  },
  "receiverTenant": {
    "state": "CONFIG_PENDING",
    "uclAssignmentId": "550e8400-e29b-41d4-a716-446655440003",
    "deploymentRegion": "cf-eu10",
    "applicationNamespace": "ias.initiator",
    "applicationUrl": "https://test.example.com",
    "applicationTenantId": "tenant-123",
    "globalTenantId": "0131f94a-3fb5-4c18-941c-d8e145f99210",
    "subdomain": "agw-test-subdomain",
    "uclSystemName": "test-system",
    "uclSystemTenantId": "550e8400-e29b-41d4-a716-446655440004",
    "configuration": {
      "credentials": {
        "outboundCommunication": {
          "oauth2ResourceIndicator": {
            "url": "http://localhost:9000/api/a2a-agent",
            "tokenServiceUrl": "https://customer-sci.accounts.ondemand.com",
            "clientId": "my-initiator-mt-ias-client-id",
            "protectedResources": ["agent-api-access"]
          }
        },
        "inboundCommunication": {
          "oauth2ResourceIndicator": {
            "clientId": "my-initiator-mt-ias-client-id",
            "protectedResources": ["sap-internal"]
          }
        }
      }
    }
  },
  "assignedTenant": {
    "state": "READY",
    "deploymentRegion": "cf-eu10",
    "applicationNamespace": "sap.agw-dev",
    "applicationUrl": "https://eu12.access.sapdas-dev.cloud.sap",
    "applicationTenantId": "partner-tenant-456",
    "uclSystemName": "agent-gateway-61f9806a",
    "uclSystemTenantId": "550e8400-e29b-41d4-a716-446655440005",
    "configuration": {
      "credentials": {
        "outboundCommunication": {
          "oauth2ResourceIndicator": {
            "url": "https://partner-api.example.com",
            "tokenServiceUrl": "https://customer-sci.accounts.ondemand.com",
            "clientId": "responder-sci-client-id",
            "protectedResources": ["api3"]
          }
        },
        "inboundCommunication": {
          "oauth2ResourceIndicator": {
            "clientId": "responder-sci-client-id",
            "protectedResources": ["api1"]
          }
        }
      }
    }
  }
}' | python -m json.tool
```

Expected: `{"state": "READY"}`

### Unassign

```bash
curl -s -X PATCH http://localhost:9000/v1/tenantMappings/tenant-123 \
  -H "Content-Type: application/json" \
  -d '{
  "context": {
    "platform": "btp",
    "accountId": "test-account",
    "uclFormationId": "550e8400-e29b-41d4-a716-446655440000",
    "uclFormationName": "test-formation",
    "uclFormationTypeId": "d23d9e9a-fd1b-4dcd-b30b-01c4e86f4f8c",
    "operation": "unassign",
    "operationId": "550e8400-e29b-41d4-a716-446655440007"
  },
  "receiverTenant": {
    "state": "DELETING",
    "uclAssignmentId": "550e8400-e29b-41d4-a716-446655440003",
    "deploymentRegion": "cf-eu10",
    "applicationNamespace": "ias.initiator",
    "applicationUrl": "https://test.example.com",
    "applicationTenantId": "tenant-123",
    "globalTenantId": "0131f94a-3fb5-4c18-941c-d8e145f99210",
    "subdomain": "test-subdomain",
    "uclSystemName": "test-system",
    "uclSystemTenantId": "550e8400-e29b-41d4-a716-446655440004"
  },
  "assignedTenant": {
    "deploymentRegion": "cf-eu10",
    "applicationNamespace": "ias.responder",
    "applicationUrl": "https://partner.example.com",
    "applicationTenantId": "partner-tenant-456",
    "uclSystemName": "partner-system",
    "uclSystemTenantId": "550e8400-e29b-41d4-a716-446655440005"
  }
}' | python -m json.tool
```

Expected: `{"state": "READY"}`

### Error: Unsupported Formation Type

Use any UUID other than `d23d9e9a-fd1b-4dcd-b30b-01c4e86f4f8c` -> HTTP 400 with `"Unsupported formation type: ..."`.

### Error: Missing facilitatorUrl

Omit `receiverTenant.configuration` or omit `facilitatorUrl` from it -> HTTP 400 with `"receiverTenant.configuration.facilitatorUrl is required for SCI App2App integration"`.

## Fragment Test Patterns

Fragment tests live in `tests/test_fragment_lifecycle.py` and test the `FragmentLifecycleObserver` **in isolation** — no SPII endpoint, no HTTP client, just the observer methods. Mock `create_fragment_client` from the observer module:

```python
@patch("observers.fragment_lifecycle.create_fragment_client")
```

### Test Setup

```python
from unittest.mock import patch, MagicMock
from sap_cloud_sdk.destination import Fragment, Level
from observers.fragment_lifecycle import FragmentLifecycleObserver

from services.spii_service import SUPPORTED_FORMATION_TYPE_ID

TEST_FACILITATOR_URL = "https://example.accounts.ondemand.com"
TEST_INITIATOR_MT_IAS_CLIENT_ID = "test-initiator-mt-ias-client-id"
TEST_AGENT_URL = "https://my-agent.example.com"
TEST_AGENT_URL_WITH_PREFIX = f"{TEST_AGENT_URL}/api/a2a-agent"
TEST_SUBDOMAIN = "agw-test-subdomain"
```

### Shared Notification Payload Builders

Fragment operations read `globalTenantId`, `subdomain`, and `uclSystemName` from **`receiverTenant`** (not `assignedTenant`):

```python
def _make_step2_notification(gtid: str = "test-global-tenant-id") -> dict:
    """Build a Step 2 notification payload for fragment observer tests."""
    return {
        "context": {
            "platform": "btp",
            "accountId": "test-account",
            "uclFormationId": "550e8400-e29b-41d4-a716-446655440000",
            "uclFormationName": "test-formation",
            "uclFormationTypeId": SUPPORTED_FORMATION_TYPE_ID,
            "operation": "assign",
            "operationId": "550e8400-e29b-41d4-a716-446655440006",
        },
        "receiverTenant": {
            "state": "CONFIG_PENDING",
            "uclAssignmentId": "550e8400-e29b-41d4-a716-446655440003",
            "deploymentRegion": "cf-eu10",
            "applicationNamespace": "my.agent.namespace",
            "applicationUrl": "https://test.example.com",
            "applicationTenantId": "tenant-123",
            "globalTenantId": gtid,
            "subdomain": TEST_SUBDOMAIN,
            "uclSystemName": "test-system",
            "uclSystemTenantId": "550e8400-e29b-41d4-a716-446655440004",
        },
        "assignedTenant": {
            "state": "READY",
            "deploymentRegion": "cf-eu10",
            "applicationNamespace": "partner.namespace",
            "applicationUrl": "https://partner.example.com",
            "applicationTenantId": "partner-tenant-456",
            "uclSystemName": "partner-system",
            "uclSystemTenantId": "550e8400-e29b-41d4-a716-446655440005",
            "configuration": {
                "credentials": {
                    "outboundCommunication": {
                        "oauth2ResourceIndicator": {
                            "url": TEST_PARTNER_BASE_URL,
                            "tokenServiceUrl": TEST_FACILITATOR_URL,
                            "clientId": "responder-sci-client-id",
                            "protectedResources": ["api3"],
                        }
                    },
                    "inboundCommunication": {
                        "oauth2ResourceIndicator": {
                            "clientId": "responder-sci-client-id",
                            "protectedResources": ["api1"],
                        }
                    },
                }
            },
        },
    }


def _make_partner_config() -> dict:
    """Build a partner config dict as passed by SPIIService to on_assign_ready."""
    return {
        "url": "https://partner-api.example.com",
        "tokenServiceUrl": TEST_FACILITATOR_URL,
        "clientId": "responder-sci-client-id",
        "protectedResources": ["api3"],
    }


def _make_unassign_notification(gtid: str = "test-global-tenant-id") -> dict:
    """Build an unassign notification payload for fragment observer tests."""
    return {
        "context": {
            "platform": "btp",
            "accountId": "test-account",
            "uclFormationId": "550e8400-e29b-41d4-a716-446655440000",
            "uclFormationName": "test-formation",
            "uclFormationTypeId": SUPPORTED_FORMATION_TYPE_ID,
            "operation": "unassign",
            "operationId": "550e8400-e29b-41d4-a716-446655440007",
        },
        "receiverTenant": {
            "state": "DELETING",
            "uclAssignmentId": "550e8400-e29b-41d4-a716-446655440003",
            "deploymentRegion": "cf-eu10",
            "applicationNamespace": "my.agent.namespace",
            "applicationUrl": "https://test.example.com",
            "applicationTenantId": "tenant-123",
            "globalTenantId": gtid,
            "subdomain": TEST_SUBDOMAIN,
            "uclSystemName": "test-system",
            "uclSystemTenantId": "550e8400-e29b-41d4-a716-446655440004",
        },
        "assignedTenant": {
            "deploymentRegion": "cf-eu10",
            "applicationNamespace": "partner.namespace",
            "applicationUrl": "https://partner.example.com",
            "applicationTenantId": "partner-tenant-456",
            "uclSystemName": "partner-system",
            "uclSystemTenantId": "550e8400-e29b-41d4-a716-446655440005",
        },
    }
```

### IAS Fragment Creation Test

```python
@patch("observers.fragment_lifecycle.create_fragment_client")
def test_ias_fragment_created_when_none_exists(mock_create_client):
    """on_assign_ready: IAS fragment is created when no matching GTID fragment exists."""
    mock_fragment_client = mock_create_client.return_value
    mock_fragment_client.list_instance_fragments.return_value = []

    observer = FragmentLifecycleObserver()
    observer.on_assign_ready(_make_step2_notification(), _make_partner_config())

    assert mock_fragment_client.create_fragment.call_count == 1

    # Verify IAS fragment
    ias_call = mock_fragment_client.create_fragment.call_args_list[0]
    ias_created = ias_call[0][0]
    assert ias_call.kwargs.get("level") == Level.SERVICE_INSTANCE
    assert ias_call.kwargs.get("tenant") == TEST_SUBDOMAIN
    assert ias_created.name.startswith("sap-managed-runtime-agw-subscriber-ias-")
    assert ias_created.properties["tokenService.body.resource"] == (
        "urn:sap:identity:application:provider:name:sap-internal"
    )
    assert ias_created.properties["tokenServiceURL"] == f"{TEST_FACILITATOR_URL}/oauth2/token"

    # Verify labels include level=SERVICE_INSTANCE and tenant= parameter
    assert mock_fragment_client.update_fragment_labels.call_count == 1
    ias_labels_call = mock_fragment_client.update_fragment_labels.call_args_list[0]
    assert ias_labels_call.kwargs.get("level") == Level.SERVICE_INSTANCE
    assert ias_labels_call.kwargs.get("tenant") == TEST_SUBDOMAIN

    ias_label_map = {lbl.key: lbl.values for lbl in ias_labels_call[0][1]}
    assert ias_label_map["sap-managed-runtime-type"] == ["subscriber.ias"]
    assert ias_label_map["sap-managed-runtime-gtid"] == ["test-global-tenant-id"]
```

### Idempotency Test — IAS Fragment Exists

```python
@patch("observers.fragment_lifecycle.create_fragment_client")
def test_ias_fragment_skipped_when_already_exists(mock_create_client):
    """on_assign_ready: IAS creation is skipped when already exists."""
    mock_fragment_client = mock_create_client.return_value
    existing_ias = Fragment(
        name="sap-managed-runtime-agw-subscriber-ias-existing",
        properties={"tokenServiceURL": f"{TEST_FACILITATOR_URL}/oauth2/token"},
    )
    mock_fragment_client.list_instance_fragments.return_value = [existing_ias]

    observer = FragmentLifecycleObserver()
    observer.on_assign_ready(_make_step2_notification(), _make_partner_config())

    # IAS skipped — no fragments created
    assert mock_fragment_client.create_fragment.call_count == 0
```

### Missing GTID Test — All Fragments Skipped

```python
@patch("observers.fragment_lifecycle.create_fragment_client")
def test_ias_fragment_skipped_when_gtid_missing(mock_create_client):
    """on_assign_ready: All fragment creation is skipped when receiverTenant.globalTenantId is absent."""
    mock_fragment_client = mock_create_client.return_value
    notification = _make_step2_notification(gtid="")
    notification["receiverTenant"].pop("globalTenantId", None)

    observer = FragmentLifecycleObserver()
    observer.on_assign_ready(notification, _make_partner_config())

    mock_fragment_client.create_fragment.assert_not_called()
```

### Fragment Deletion on Unassign

```python
@patch("observers.fragment_lifecycle.create_fragment_client")
def test_ias_fragment_deleted_on_unassign(mock_create_client):
    """on_unassign: existing fragment is deleted when GTID matches."""
    mock_fragment_client = mock_create_client.return_value
    existing_fragment = Fragment(
        name="sap-managed-runtime-agw-subscriber-ias-existing", properties={}
    )
    mock_fragment_client.list_instance_fragments.return_value = [existing_fragment]

    observer = FragmentLifecycleObserver()
    observer.on_unassign(_make_unassign_notification())

    mock_fragment_client.delete_fragment.assert_called_once_with(
        existing_fragment.name, level=Level.SERVICE_INSTANCE, tenant=TEST_SUBDOMAIN
    )


@patch("observers.fragment_lifecycle.create_fragment_client")
def test_ias_fragment_delete_skipped_when_none_exists(mock_create_client):
    """on_unassign: delete is skipped gracefully when no fragment matches the GTID."""
    mock_fragment_client = mock_create_client.return_value
    mock_fragment_client.list_instance_fragments.return_value = []

    observer = FragmentLifecycleObserver()
    observer.on_unassign(_make_unassign_notification())

    mock_fragment_client.delete_fragment.assert_not_called()


@patch("observers.fragment_lifecycle.create_fragment_client")
def test_ias_fragment_delete_skipped_when_gtid_missing_on_unassign(mock_create_client):
    """on_unassign: delete is skipped when receiverTenant.globalTenantId is absent."""
    mock_fragment_client = mock_create_client.return_value
    notification = _make_unassign_notification(gtid="")
    notification["receiverTenant"].pop("globalTenantId", None)

    observer = FragmentLifecycleObserver()
    observer.on_unassign(notification)

    mock_fragment_client.list_instance_fragments.assert_not_called()
    mock_fragment_client.delete_fragment.assert_not_called()
```

### Integration Test — Observer Wired to SPIIService

To verify the full flow (SPII protocol triggers observer), you can write an integration test that wires a real `FragmentLifecycleObserver` into `SPIIService` and hits the SPII endpoint via an HTTP client. These tests require both the SPII and fragment mocks:

```python
@patch("observers.fragment_lifecycle.create_fragment_client")
def test_step2_triggers_fragment_creation_via_observer(mock_create_client, client):
    """Integration: Step 2 via HTTP endpoint triggers FragmentLifecycleObserver.on_assign_ready."""
    mock_fragment_client = mock_create_client.return_value
    mock_fragment_client.list_instance_fragments.return_value = []

    response = client.patch("/v1/tenantMappings/tenant-123", json=_make_step2_payload())

    assert response.status_code == 200
    assert response.json()["state"] == "READY"
    assert mock_fragment_client.create_fragment.call_count == 1  # IAS
```

Note: the `client` fixture must wire `FragmentLifecycleObserver` into the `SPIIService` used by the endpoint. See the wiring pattern in the main SKILL.md.
