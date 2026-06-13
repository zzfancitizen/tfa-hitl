# Destination Fragment Lifecycle

This document details the full lifecycle of destination fragments created and managed by the Agent Gateway SPII implementation. Fragments are the mechanism by which the Agent Gateway discovers how to authenticate and route traffic to subscriber tenants after a UCL formation is established.

For the complete `FragmentLifecycleObserver` implementation, see the **Destination Fragment Lifecycle** section in [SKILL.md](../SKILL.md).

## What Are Destination Fragments?

A **destination fragment** is a reusable configuration snippet managed by the SAP BTP Destination Service. Fragments store key-value properties (like token service URLs or API endpoint URLs) and can be discovered via **labels** — arbitrary key-value metadata attached to each fragment.

In the Agent Gateway context, fragments serve two purposes:

1. **IAS Fragment**: Stores the subscriber's IAS token service configuration so the Agent Gateway can obtain authentication tokens for the subscriber tenant.

The MCP destination fragment will be addressed in a subsequent SPII implementation with LoB systems, via a dedicated LoB formation type.

## Architectural Context — Observer Pattern

Fragment management is **not** part of the SPII service. The SPII service (`SPIIService`) handles only the protocol: state machine, config exchange, and validation. After completing a lifecycle event, it notifies registered observers. The `FragmentLifecycleObserver` reacts to these notifications by creating or deleting fragments.

This separation ensures:
- The SPII service has zero knowledge of fragments, destinations, or the SAP Cloud SDK.
- Fragment logic can be tested in isolation without standing up the full SPII endpoint.
- New observers (audit logging, webhooks, metrics) can be added without modifying the SPII service.

## Data Flow

```
UCL Formation Service
        |
        | PATCH /v1/tenantMappings/{tenantId}
        | Step 2: receiver=CONFIG_PENDING, assigned=READY
        v
+----------------------------------------------------------------------+
|  SPIIService._handle_assign() -- Step 2                              |
|                                                                      |
|  1. sci_app2app_service.handle_config_pending()                      |
|     -> Extract partner config (tokenServiceUrl, clientId, etc.)      |
|                                                                      |
|  2. self._notify_assign_ready(notification_data, partner_config)     |
|     -> Notifies all registered observers                             |
|                                                                      |
|  3. Store partner config, return READY                               |
+----------------------------------------------------------------------+
        |
        | Observer notification
        v
+----------------------------------------------------------------------+
|  FragmentLifecycleObserver.on_assign_ready()                         |
|                                                                      |
|  1. _create_ias_fragment(notification_data, tokenServiceUrl)         |
|     +----------------------------------------------------------+    |
|     | Extract subdomain from receiverTenant.subdomain            |    |
|     | Idempotency check: list_instance_fragments by GTID label   |    |
|     |   (tenant=subdomain)                                       |    |
|     | If exists -> skip                                          |    |
|     | Else:                                                      |    |
|     |   Create Fragment (level=SERVICE_INSTANCE, tenant=sub):    |    |
|     |     name: sap-managed-runtime-agw-subscriber-ias-{uuid}    |    |
|     |     properties:                                            |    |
|     |       tokenService.body.resource:                          |    |
|     |         urn:sap:identity:application:provider:name:        |    |
|     |         sap-internal                                       |    |
|     |       tokenServiceURL: {tokenServiceUrl}/oauth2/token      |    |
|     |   Apply labels (level=SERVICE_INSTANCE, tenant=sub):       |    |
|     |     sap-managed-runtime-type = subscriber.ias              |    |
|     |     sap-managed-runtime-gtid = {globalTenantId}            |    |
|     +----------------------------------------------------------+    |
+----------------------------------------------------------------------+

UCL Formation Service
        |
        | PATCH /v1/tenantMappings/{tenantId}
        | Operation: unassign
        v
+----------------------------------------------------------------------+
|  SPIIService._handle_unassign()                                      |
|                                                                      |
|  1. Remove assignment from in-memory store                           |
|                                                                      |
|  2. self._notify_unassign(notification_data)                         |
|     -> Notifies all registered observers                             |
|                                                                      |
|  3. Return READY                                                     |
+----------------------------------------------------------------------+
        |
        | Observer notification
        v
+----------------------------------------------------------------------+
|  FragmentLifecycleObserver.on_unassign()                             |
|                                                                      |
|  1. _delete_fragments(notification_data)                             |
|     +----------------------------------------------------------+    |
|     | Extract subdomain from receiverTenant.subdomain            |    |
|     | List all fragments by GTID label                           |    |
|     |   (level=SERVICE_INSTANCE, tenant=subdomain)               |    |
|     | Delete each fragment matching the GTID                     |    |
|     |   (level=SERVICE_INSTANCE, tenant=subdomain)               |    |
|     +----------------------------------------------------------+    |
+----------------------------------------------------------------------+
```

## SAP Cloud SDK Fragment API

### Imports

```python
from sap_cloud_sdk.destination import (
    Fragment,
    Label,
    Level,
    ListOptions,
    create_fragment_client,
)
```

### Client Creation

```python
fragment_client = create_fragment_client(instance="default")
```

The `instance` parameter must match the destination service instance name in `app.yaml` under `spec.requires`.

### Core Operations

All operations use `Level.SERVICE_INSTANCE` and accept an optional `tenant` parameter (the subscriber's subdomain from `receiverTenant.subdomain`).

| Operation | Method |
|---|---|
| List with label filter | `fragment_client.list_instance_fragments(filter=ListOptions(filter_labels=[...]), tenant=subdomain)` |
| Create | `fragment_client.create_fragment(fragment, level=Level.SERVICE_INSTANCE, tenant=subdomain)` |
| Apply labels | `fragment_client.update_fragment_labels(name, labels, level=Level.SERVICE_INSTANCE, tenant=subdomain)` |
| Delete | `fragment_client.delete_fragment(name, level=Level.SERVICE_INSTANCE, tenant=subdomain)` |

### Label Filtering

```python
fragments = fragment_client.list_instance_fragments(
    tenant=subdomain,
    filter=ListOptions(
        filter_labels=[
            Label(key="sap-managed-runtime-gtid", values=["<globalTenantId>"])
        ]
    ),
)
```

### Fragment Model

```python
fragment = Fragment(
    name="sap-managed-runtime-agw-subscriber-ias-<uuid>",
    properties={
        "tokenService.body.resource": "urn:sap:identity:application:provider:name:sap-internal",
        "tokenServiceURL": "https://example.accounts.ondemand.com/oauth2/token",
    },
)
```

### Label Model

```python
labels = [
    Label(key="sap-managed-runtime-type", values=["subscriber.ias"]),
    Label(key="sap-managed-runtime-gtid", values=["<globalTenantId>"]),
]
```

## IAS Fragment — Property Derivation

| Property | Source | Example |
|---|---|---|
| `tokenService.body.resource` | Hardcoded: `urn:sap:identity:application:provider:name:sap-internal` | `urn:sap:identity:application:provider:name:sap-internal` |
| `tokenServiceURL` | `partner_config.tokenServiceUrl` from SPII Step 2, with `/oauth2/token` appended | `https://example.accounts.ondemand.com/oauth2/token` |

The `tokenServiceUrl` is extracted from the partner's `assignedTenant.configuration.credentials.outboundCommunication.oauth2ResourceIndicator.tokenServiceUrl` during `sci_app2app_service.handle_config_pending()` and passed to the observer via `on_assign_ready(notification_data, partner_config)`. The observer appends `/oauth2/token` to form the complete token endpoint URL.

## Fragment Deletion

When a tenant is removed from a UCL formation (unassign operation), all destination fragments associated with that tenant must be cleaned up. The deletion uses the `sap-managed-runtime-gtid` label to find and remove all fragments in a single pass, scoped to the tenant's `subdomain` (read from `receiverTenant.subdomain`). All operations use `Level.SERVICE_INSTANCE`.

### Behavior on Edge Cases

| Scenario | Behavior |
|---|---|
| `receiverTenant.globalTenantId` is missing or empty | Skip deletion with warning log |
| `receiverTenant.subdomain` is missing or None | Passed as None to API (service instance scope) |
| No fragments found for the GTID | Log info, return without error |
| Multiple fragments exist for the GTID | All are deleted in a loop |
| Fragment deletion fails (API error) | Exception propagates to caller — UCL will retry on 500 |

## Idempotency Strategy

All fragment operations are designed to be idempotent:

| Operation | Idempotency Check | Behavior on Duplicate |
|---|---|---|
| IAS creation | `list_instance_fragments` by GTID label (tenant=subdomain) | If any fragment exists for the GTID, skip creation |
| Deletion | `list_instance_fragments` by GTID label (tenant=subdomain) | If no fragments found, log and return |

This ensures that retried SPII notifications (UCL may resend on 500 or timeout) do not create duplicate fragments.

## Error Handling and Graceful Degradation

The observer handles errors gracefully to avoid blocking the SPII flow:

- **Missing `globalTenantId`**: Skip with warning log (both creation and deletion). Read from `receiverTenant.globalTenantId`.
- **No fragments to delete**: Informational log only
- **Destination Service API failure**: Exception propagates up through the observer to the SPII endpoint handler which returns HTTP 500. UCL will then retry the notification.
