---
name: sap-agw-spii-implementation
description: Implement the UCL SPII v3.0.0 (Service Provider Integration Interface) for the
  App Foundation Agent Gateway (A2A agent). Use this skill whenever the user needs to
  add, fix, modify, or understand the SPII implementation in an agent that uses the A2A SDK
  and App Foundation runtime — including the SCI App2App oauth2ResourceIndicator integration
  contract, the formation type gating, the SCI facilitatorUrl exchange, the Starlette
  route injection pattern, or the destination Fragment lifecycle (IAS fragment
  creation after SPII Step 2, fragment deletion on unassign). Also use when troubleshooting
  SPII endpoint errors, managing destination fragments, updating env vars, writing SPII
  tests, or adapting the gateway SPII for a new formation type.
compatibility: Python 3.10+, Starlette, Pydantic v2, A2A SDK (a2a-sdk[http-server]),
  sap-cloud-sdk (destination module).
metadata:
  author: sap-agw
  version: "4.0.0"
  protocol: spii-v3
  formation-type-id: "d23d9e9a-fd1b-4dcd-b30b-01c4e86f4f8c"
---

# Agent Gateway SPII Implementation

This skill covers the **complete, production SPII implementation** used by the A2A agent gateway, including the **destination Fragment lifecycle** that provisions Agent Gateway connectivity after SPII completes. It is a **standalone skill** — everything you need is here or in the bundled references.

## What is SPII?

UCL SPII v3.0.0 (Service Provider Integration Interface) lets BTP applications participate in UCL formations. When a customer creates a formation that includes your agent, UCL sends a `PATCH /v1/tenantMappings/{tenantId}` notification. Your agent responds with credentials so the other formation participant can call your APIs — and vice versa.

The protocol has two steps:
- **Step 1**: Both parties see `INITIAL` state. You return your config and go to `CONFIG_PENDING`.
- **Step 2**: You are `CONFIG_PENDING`, the other party is `READY` (they've processed your config). You receive their config, store it, return `READY`.

## Agent Gateway Specifics

This implementation adds the following on top of the base SPII protocol:

- **Formation type gate**: Only `d23d9e9a-fd1b-4dcd-b30b-01c4e86f4f8c` is accepted — others return HTTP 400. This ID is fixed and non-configurable.
- **Integration contract**: SCI App2App `oauth2ResourceIndicator` (bidirectional) — not basic auth.
- **Config input**: `receiverTenant.configuration.facilitatorUrl` from the SCI Facilitator (required in Step 1).
- **Route injection**: SPII routes must be prepended before the A2A SDK's catch-all route.
- **Fragment lifecycle**: After SPII Step 2 completes, an IAS destination fragment is created via the SAP Cloud SDK Destination Service. On unassign, all fragments for the tenant are deleted. This enables the Agent Gateway to route traffic to the correct subscriber tenant. The MCP destination fragment will be addressed in a subsequent SPII implementation with LoB systems.

## File Layout

```
app/
├── main.py                         # Route injection + MTLSAuthMiddleware setup
├── api/spii.py                     # PATCH /v1/tenantMappings/{tenantId} handler
├── middleware/mtls_auth.py         # Certificate validation (sap:cmp-mtls:v1)
├── models/spii.py                  # Pydantic models for SPII payloads
├── observers/
│   └── fragment_lifecycle.py       # Observer: fragment create/delete on SPII events
└── services/
    ├── spii_service.py             # State machine + formation type gate (pure protocol)
    └── sci_app2app_service.py      # SCI App2App integration contract
tests/
├── test_spii.py                    # SPII protocol tests
└── test_fragment_lifecycle.py      # Fragment observer tests (isolated)
```

**Separation of concerns**: The SPII service handles *only* the trust negotiation protocol (state machine, config exchange, idempotency). Fragment management lives in a separate Observer that reacts to SPII lifecycle events. This keeps each module testable in isolation and avoids coupling protocol logic to infrastructure side-effects.

## SCI App2App Configuration Contract

### Step 1 — What we send back (CONFIG_PENDING)

Read `facilitatorUrl` from `receiverTenant.configuration.facilitatorUrl` (raise `ValueError` if absent — this is the SCI token endpoint for the customer's tenant). Read `INITIATOR_MT_IAS_CLIENT_ID` and `AGENT_PUBLIC_URL` env vars. Return:

```json
{
  "credentials": {
    "outboundCommunication": {
      "oauth2ResourceIndicator": {
        "url": "<AGENT_PUBLIC_URL>/api/a2a-agent",
        "tokenServiceUrl": "<facilitatorUrl>",
        "clientId": "<INITIATOR_MT_IAS_CLIENT_ID>",
        "protectedResources": ["agent-api-access"]
      }
    },
    "inboundCommunication": {
      "oauth2ResourceIndicator": {
        "clientId": "<INITIATOR_MT_IAS_CLIENT_ID>",
        "protectedResources": ["sap-internal"]
      }
    }
  }
}
```

Note: `agent_url = f"{AGENT_PUBLIC_URL.rstrip('/')}/api/a2a-agent"`.

### Step 2 — What we receive (READY)

The partner's config arrives in `assignedTenant.configuration` with the same shape. Extract:
- `credentials.outboundCommunication.oauth2ResourceIndicator` (required — their APIs they expose to us)
- `credentials.inboundCommunication.oauth2ResourceIndicator` (optional — the APIs they consume from us)

Store the extracted `partner_config` in `assignments_store` for runtime use.

## Route Injection

The A2A SDK builds a Starlette app with a catch-all route. SPII routes **must be inserted at index 0** so they win before the catch-all:

```python
spii_routes = create_spii_routes()
app = server.build()  # A2AStarletteApplication.build()

# SPII routes at the beginning, before A2A's catch-all
for i, route in enumerate(spii_routes):
    app.routes.insert(i, route)

app.add_middleware(MTLSAuthMiddleware, path_prefixes=["/v1/tenantMappings"])
```

## Destination Fragment Lifecycle

After SPII Step 2 completes (the agent transitions from `CONFIG_PENDING` to `READY`), destination fragments must be created to enable the Agent Gateway to route authenticated traffic to the correct subscriber tenant. On unassign, all fragments for the tenant are deleted.

### Design Principle — Separation of Concerns

The SPII protocol (trust negotiation) and the fragment lifecycle (infrastructure provisioning) are **two distinct responsibilities**. The SPII service must not contain fragment creation logic directly — doing so couples protocol handling to infrastructure side-effects, making both harder to test and extend.

Use the **Observer pattern** to decouple them:

- **`SPIIService`** handles the protocol: state machine, config exchange, validation. After completing a lifecycle step, it **notifies** registered observers.
- **`FragmentLifecycleObserver`** reacts to SPII events by creating or deleting fragments. It knows nothing about the SPII protocol.
- New observers (audit logging, webhooks, metrics) can be added without modifying the SPII service.

### Observer Protocol

Define a simple protocol that observers must implement:

See [templates/app/observers/base.py](templates/app/observers/base.py) for the full implementation.

### Fragment Lifecycle Observer

The observer encapsulates all fragment CRUD operations. It is the **only** module that imports from `sap_cloud_sdk.destination`.

All fragment operations use `Level.SERVICE_INSTANCE` and the `list_instance_fragments` method — not `Level.SUB_ACCOUNT` — because destination fragments in the Agent Gateway context are scoped to the service instance, not the subaccount.

See [templates/app/observers/fragment_lifecycle.py](templates/app/observers/fragment_lifecycle.py) for the full implementation.

### Wiring the Observer into the SPII Service

The `SPIIService` accepts observers at construction time. After each lifecycle event, it notifies all observers:

```python
# In SPIIService.__init__():
class SPIIService:
    def __init__(self, observers: list[SPIIObserver] | None = None):
        self._observers = observers or []
```

```python
# In main.py, at startup:
from observers.fragment_lifecycle import FragmentLifecycleObserver

fragment_observer = FragmentLifecycleObserver()
spii_service = SPIIService(observers=[fragment_observer])
```

See the Service Layer section below for how `_notify_assign_ready` and `_notify_unassign` are called.

### Overview

| Trigger | Observer Method | What Happens |
|---|---|---|
| Step 2 (assign, `CONFIG_PENDING` -> `READY`) | `on_assign_ready()` | Creates IAS fragment |
| Unassign | `on_unassign()` | Deletes all fragments matching the tenant's `globalTenantId` |

For the full fragment lifecycle reference with data flow diagrams, see [references/fragment-lifecycle.md](references/fragment-lifecycle.md).

## Deployment Configuration

### app.yaml — Destination Service Binding

The destination service is provisioned by default:

```yaml
apiVersion: workload.appfnd.sap/v1
kind: Agent
metadata:
  name: my-agent
  namespace: my-agent
spec:
  container:
    buildPath: .
    port: 9000
    env:
      - name: INITIATOR_MT_IAS_CLIENT_ID
        valueFrom:
          secretKeyRef:
            name: identity-service
            key: clientid
      - name: INITIATOR_MT_IAS_CERT
        valueFrom:
          secretKeyRef:
            name: identity-service
            key: certificate
      - name: INITIATOR_MT_IAS_KEY
        valueFrom:
          secretKeyRef:
            name: identity-service
            key: key
  resources:
    requests:
      memory: "512Mi"
      cpu: "50m"
    limits:
      memory: "1Gi"
      cpu: "200m"
  service:
    apiAuth:
      - path: /.well-known/*
        type: no_auth
      - path: /*
        type: jwt
```

## Environment Variables

| Variable | Purpose | Required |
|---|---|---|
| `INITIATOR_MT_IAS_CLIENT_ID` | Client ID for the IAS multi-tenant app; sent in both outbound and inbound `oauth2ResourceIndicator.clientId` | Yes |
| `INITIATOR_MT_IAS_CERT` | IAS client certificate for mTLS authentication | Yes (prod) |
| `INITIATOR_MT_IAS_KEY` | IAS client certificate private key | Yes (prod) |
| `AGENT_PUBLIC_URL` | Public base URL of the agent; used to build `outboundCommunication.url` as `{AGENT_PUBLIC_URL}/api/a2a-agent` | Yes |
| `UCL_CLIENT_CERT_CN` | Expected CN in UCL's mTLS certificate | Prod only |
| `UCL_CLIENT_CERT_ORG` | Expected O in UCL's mTLS certificate | Prod only |
| `UCL_CLIENT_CERT_SUBJECT` | Full expected Subject DN (alternative to CN+ORG) | Prod only |

In dev/test, omit `UCL_CLIENT_CERT_*` — the mTLS middleware then passes all requests with a warning log.

## Implementation Steps

### 1. Models (`app/models/spii.py`)

The Pydantic models cover the complete SPII v3.0.0 payload. Pay attention to the field validators that coerce empty strings to `None` — UCL sends empty strings for optional fields in real-world payloads (especially in unassign operations):

See [templates/app/models/spii.py](templates/app/models/spii.py) for the full implementation.

The `AssignedTenant` validators are critical — real UCL unassign payloads send `"state": ""` and `"uclAssignmentId": ""` as empty strings rather than omitting the fields. Without these validators, Pydantic would reject those payloads. The `TenantInfo` validators handle the same pattern for `globalTenantId`, `subdomain`, and `subaccountId`.

### 2. SPII Endpoint (`app/api/spii.py`)

See [templates/app/api/spii.py](templates/app/api/spii.py) for the full implementation.

### 3. Service Layer (`app/services/spii_service.py`)

The SPII service handles **only** the protocol: validation, state machine, config exchange, idempotency. It does **not** import `sap_cloud_sdk` or manage fragments. Side-effects are delegated to observers.

See [templates/app/services/spii_service.py](templates/app/services/spii_service.py) for the full implementation.

Note how `SPIIService` has **zero knowledge** of fragments, destinations, or the SAP Cloud SDK. It calls `self._notify_assign_ready()` and `self._notify_unassign()` — observers decide what to do.

Idempotency key: `{uclAssignmentId}:{operation}`. On duplicate, return stored state.

### 4. SCI App2App Service (`app/services/sci_app2app_service.py`)

See [templates/app/services/sci_app2app_service.py](templates/app/services/sci_app2app_service.py) for the full implementation.

### 5. mTLS Middleware (`app/middleware/mtls_auth.py`)

Validates `X-SSL-Client-Subject-DN` header set by the platform gateway. Dev-friendly: if no `UCL_CLIENT_CERT_*` env vars are set, all requests pass with a warning log.

See [templates/app/middleware/mtls_auth.py](templates/app/middleware/mtls_auth.py) for the full implementation.

Get the correct Subject DN for your environment from `GET https://compass-gateway.mps.kyma.cloud.sap/v1/info` (prod). See [references/mtls.md](references/mtls.md) for all environment URLs and security checklist.

## State Machine

```
receiverTenant.state | assignedTenant.state | operation | Action
---------------------|----------------------|-----------|-------
INITIAL              | INITIAL / "" / CONFIG_PENDING | assign | Step 1 -> CONFIG_PENDING + config
ERROR                | INITIAL / "" / CONFIG_PENDING | assign | Step 1 retry -> CONFIG_PENDING + config
CONFIG_PENDING       | READY                | assign    | Step 2 -> READY
ERROR                | READY                | assign    | Step 2 retry -> READY
any                  | any                  | unassign  | Delete from store -> READY
```

## Request Payload Structure

```json
{
  "context": {
    "platform": "btp",
    "accountId": "global-account-id",
    "uclFormationId": "uuid",
    "uclFormationName": "my-formation",
    "uclFormationTypeId": "d23d9e9a-fd1b-4dcd-b30b-01c4e86f4f8c",
    "operation": "assign|unassign",
    "operationId": "uuid"
  },
  "receiverTenant": {
    "state": "INITIAL|CONFIG_PENDING|ERROR|DELETING",
    "uclAssignmentId": "uuid",
    "applicationTenantId": "local-tenant-id",
    "applicationNamespace": "ias.initiator",
    "applicationUrl": "https://your-agent.example.com",
    "deploymentRegion": "cf-eu10",
    "uclSystemName": "my-system",
    "uclSystemTenantId": "uuid",
    "globalTenantId": "optional-gtid",
    "subdomain": "optional-subdomain",
    "subaccountId": "optional-uuid",
    "configuration": {
      "facilitatorUrl": "https://customer-sci.accounts.ondemand.com"
    }
  },
  "assignedTenant": {
    "state": "INITIAL|CONFIG_PENDING|READY|ERROR|",
    "applicationTenantId": "partner-tenant-id",
    "applicationNamespace": "ias.responder",
    "applicationUrl": "https://partner.example.com",
    "deploymentRegion": "cf-eu10",
    "uclSystemName": "partner-system",
    "uclSystemTenantId": "uuid",
    "configuration": null
  }
}
```

Note: `assignedTenant.state` can be an empty string `""` in real-world unassign payloads — the Pydantic validators coerce this to `None`.

## Error Handling

- **400 Bad Request**: validation errors (`context.operation` missing, unsupported formation type, missing `facilitatorUrl`)
- **500 Internal Server Error**: unexpected server errors — UCL will retry on 500

## Idempotency

Use `receiverTenant.uclAssignmentId` as the unique key for storing assignment state. Idempotency lock key: `{uclAssignmentId}:{operation}`. If a duplicate notification arrives while processing, return the current stored state.

## Known Issues

- **In-memory store**: `assignments_store` is reset on process restart. Acceptable for dev; use persistent storage for multi-instance prod.
- **MCP destination fragment**: The MCP and MCP technical destination fragments will be addressed in a subsequent SPII implementation with LoB systems, via a dedicated LoB formation type.

## Reference Files

| File | Description |
|------|-------------|
| [references/swagger.yaml](references/swagger.yaml) | Complete OpenAPI spec for SPII v3.0.0 |
| [references/mtls.md](references/mtls.md) | mTLS setup, certificate validation, UCL environment URLs, and security checklist |
| [references/state-machine.md](references/state-machine.md) | Detailed state transition logic with Python patterns |
| [references/testing.md](references/testing.md) | pytest suite description + full curl examples |
| [references/fragment-lifecycle.md](references/fragment-lifecycle.md) | Destination Fragment lifecycle: data flow, SAP Cloud SDK API reference, property derivation, idempotency, and edge cases |
