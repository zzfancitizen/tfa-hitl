# SPII State Machine

This document details the state transitions and handling logic for UCL SPII tenant mapping notifications.

## Assignment States

| State | Description | Can Transition To |
|-------|-------------|-------------------|
| `INITIAL` | First notification for this assignment | `CONFIG_PENDING`, `READY`, `ERROR` |
| `CONFIG_PENDING` | Awaiting configuration from other party | `READY`, `ERROR` |
| `READY` | Assignment fully configured | - (terminal for assign) |
| `ERROR` | Processing failed, may retry | `CONFIG_PENDING`, `READY` |
| `DELETING` | Unassign in progress | `READY` (confirms deletion) |

## Two-Step Configuration Exchange

The standard SPII flow involves two notifications per participant:

```
+----------------------------------------------------------------+
|                     UCL Formation                              |
+----------------------------------------------------------------+
|                                                                |
|  Step 1: Both parties INITIAL                                  |
|  +----------+                           +----------+           |
|  |  Your    |  receiverTenant.state:    |  Other   |           |
|  |  App     |  INITIAL                  |  Party   |           |
|  |          |  assignedTenant.state:    |          |           |
|  |          |  INITIAL                  |          |           |
|  +----------+                           +----------+           |
|       |                                                        |
|       v                                                        |
|  Send your config, return CONFIG_PENDING                       |
|                                                                |
|  Step 2: You CONFIG_PENDING, Other READY                       |
|  +----------+                           +----------+           |
|  |  Your    |  receiverTenant.state:    |  Other   |           |
|  |  App     |  CONFIG_PENDING           |  Party   |           |
|  |          |  assignedTenant.state:    |          |           |
|  |          |  READY                    |          |           |
|  +----------+                           +----------+           |
|       |                                                        |
|       v                                                        |
|  Store received config, return READY                           |
|  Notify observers (e.g. FragmentLifecycleObserver):            |
|    -> Create IAS destination fragment (idempotent)             |
|                                                                |
+----------------------------------------------------------------+
```

## State Decision Logic

```python
def determine_response(notification: dict) -> dict:
    """Determine SPII response based on current states."""

    operation = notification["context"]["operation"]
    receiver_state = notification["receiverTenant"]["state"]
    assigned_state = notification["assignedTenant"].get("state", "")
    assigned_config = notification["assignedTenant"].get("configuration")

    # Unassign operation
    if operation == "unassign":
        cleanup_assignment(notification["receiverTenant"]["uclAssignmentId"])
        # Notify observers (e.g. fragment deletion)
        notify_unassign(notification)
        return {"state": "READY"}

    # Assign operation - determine step based on states

    # Step 1: Both INITIAL - send our config
    if receiver_state == "INITIAL" and assigned_state == "INITIAL":
        return {
            "state": "CONFIG_PENDING",
            "configuration": build_our_config()
        }

    # Step 1 (retry): We're in ERROR, assigned still INITIAL/CONFIG_PENDING
    if receiver_state == "ERROR" and assigned_state in ["INITIAL", "CONFIG_PENDING"]:
        return {
            "state": "CONFIG_PENDING",
            "configuration": build_our_config()
        }

    # Step 2: We're CONFIG_PENDING, assigned is READY with config
    if receiver_state == "CONFIG_PENDING" and assigned_state == "READY":
        partner_config = store_received_config(assigned_config)
        # Notify observers (e.g. fragment creation)
        notify_assign_ready(notification, partner_config)
        return {"state": "READY"}

    # Step 2 (retry): We're in ERROR, assigned is READY
    if receiver_state == "ERROR" and assigned_state == "READY":
        partner_config = store_received_config(assigned_config)
        # Notify observers -- idempotent, safe to call on retry
        notify_assign_ready(notification, partner_config)
        return {"state": "READY"}

    # Unexpected state combination
    return {"state": "CONFIG_PENDING"}
```

## Complete Implementation

```python
import logging
import os
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


class AssignmentState(str, Enum):
    INITIAL = "INITIAL"
    CONFIG_PENDING = "CONFIG_PENDING"
    READY = "READY"
    ERROR = "ERROR"


class ValidationError(Exception):
    pass


class StatusReport:
    def __init__(
        self,
        state: AssignmentState,
        configuration: Optional[Dict[str, Any]] = None,
        error: Optional[str] = None,
    ):
        self.state = state.value if isinstance(state, AssignmentState) else state
        self.configuration = configuration
        self.error = error


# In-memory storage (use database in production)
assignments_store: Dict[str, Dict[str, Any]] = {}


async def process_notification(notification: dict, observers: list) -> StatusReport:
    """Process SPII notification and return status.

    The observers list contains SPIIObserver instances that react to
    lifecycle events (e.g. FragmentLifecycleObserver for fragment CRUD).
    The protocol logic here has zero knowledge of what observers do.
    """
    context = notification.get("context", {})
    receiver = notification.get("receiverTenant", {})
    assigned = notification.get("assignedTenant", {})

    operation = context.get("operation")
    ucl_assignment_id = str(receiver.get("uclAssignmentId", ""))
    receiver_state = receiver.get("state")
    assigned_state = assigned.get("state", "")
    assigned_config = assigned.get("configuration")

    # Handle unassign
    if operation == "unassign":
        if ucl_assignment_id in assignments_store:
            del assignments_store[ucl_assignment_id]
        for observer in observers:
            observer.on_unassign(notification)
        return StatusReport(state=AssignmentState.READY)

    # Handle assign - Step 1
    if receiver_state in ["INITIAL", "ERROR"] and assigned_state in [
        "INITIAL", "CONFIG_PENDING", ""
    ]:
        config = build_outbound_config(notification)

        assignments_store[ucl_assignment_id] = {
            "ucl_assignment_id": ucl_assignment_id,
            "ucl_formation_id": str(context.get("uclFormationId", "")),
            "ucl_formation_type_id": str(context.get("uclFormationTypeId", "")),
            "state": AssignmentState.CONFIG_PENDING.value,
            "step": 1,
            "sent_configuration": config,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }

        return StatusReport(state=AssignmentState.CONFIG_PENDING, configuration=config)

    # Handle assign - Step 2
    if receiver_state in ["CONFIG_PENDING", "ERROR"] and assigned_state == "READY":
        partner_config = extract_partner_config(assigned_config)

        assignment = assignments_store.get(ucl_assignment_id, {})
        assignment.update({
            "state": AssignmentState.READY.value,
            "step": 2,
            "received_configuration": assigned_config,
            "partner_config": partner_config,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        })
        assignments_store[ucl_assignment_id] = assignment

        for observer in observers:
            observer.on_assign_ready(notification, partner_config)

        return StatusReport(state=AssignmentState.READY)

    # Unexpected state - return CONFIG_PENDING to continue
    logger.warning(
        f"Unexpected state combination: receiver={receiver_state}, "
        f"assigned={assigned_state}"
    )
    return StatusReport(state=AssignmentState.CONFIG_PENDING)


def build_outbound_config(notification: dict) -> Dict[str, Any]:
    """Build SCI App2App oauth2ResourceIndicator configuration.

    See sci_app2app_service.handle_initial() in SKILL.md for the full implementation.
    """
    receiver = notification.get("receiverTenant", {})
    receiver_config = receiver.get("configuration") or {}
    facilitator_url = receiver_config.get("facilitatorUrl")

    if not facilitator_url:
        raise ValueError(
            "receiverTenant.configuration.facilitatorUrl is required "
            "for SCI App2App integration"
        )

    client_id = os.getenv("INITIATOR_MT_IAS_CLIENT_ID", "")
    agent_url = f"{os.getenv('AGENT_PUBLIC_URL', '').rstrip('/')}/api/a2a-agent"

    return {
        "credentials": {
            "outboundCommunication": {
                "oauth2ResourceIndicator": {
                    "url": agent_url,
                    "tokenServiceUrl": facilitator_url,
                    "clientId": client_id,
                    "protectedResources": ["agent-api-access"],
                }
            },
            "inboundCommunication": {
                "oauth2ResourceIndicator": {
                    "clientId": client_id,
                    "protectedResources": ["sap-internal"],
                }
            },
        }
    }
```

## Handling Retries

UCL may resend notifications when:
- Previous notification returned 500 error
- Previous state was `ERROR`
- Network timeout occurred

Always check `receiverTenant.state` to determine if this is a retry:
- `INITIAL` -> First notification
- `ERROR` -> Retry after failure
- `CONFIG_PENDING` -> Continuation (Step 2)

Observer methods (e.g. `on_assign_ready`, `on_unassign`) must be **idempotent** since they may be called multiple times for the same assignment during retries.

## Idempotency Pattern

```python
# Prevent duplicate processing
processing_locks: Dict[str, datetime] = {}

async def handle_notification(notification: dict, observers: list) -> StatusReport:
    receiver = notification.get("receiverTenant", {})
    context = notification.get("context", {})

    ucl_assignment_id = str(receiver.get("uclAssignmentId", ""))
    operation = context.get("operation")
    lock_key = f"{ucl_assignment_id}:{operation}"

    # Check for concurrent processing
    if lock_key in processing_locks:
        assignment = assignments_store.get(ucl_assignment_id)
        if assignment:
            return StatusReport(
                state=AssignmentState(assignment["state"]),
                configuration=assignment.get("sent_configuration"),
            )
        return StatusReport(state=AssignmentState.READY)

    try:
        processing_locks[lock_key] = datetime.now(timezone.utc)
        return await process_notification(notification, observers)
    finally:
        if lock_key in processing_locks:
            del processing_locks[lock_key]
```

## Common State Scenarios

### Scenario 1: Simple Integration
Both parties exchange oauth2ResourceIndicator configuration. Observers are notified in Step 2 (e.g. `FragmentLifecycleObserver` creates the IAS fragment).

| Notification | receiverTenant.state | assignedTenant.state | Response |
|--------------|---------------------|---------------------|----------|
| 1 | INITIAL | INITIAL | CONFIG_PENDING + oauth2ResourceIndicator config |
| 2 | CONFIG_PENDING | READY | READY (observers notified: IAS fragment created) |

### Scenario 2: Retry After Error
First attempt failed, UCL retries. Observer idempotency ensures no duplicate fragments.

| Notification | receiverTenant.state | assignedTenant.state | Response |
|--------------|---------------------|---------------------|----------|
| 1 | INITIAL | INITIAL | ERROR (returned 500) |
| 2 | ERROR | CONFIG_PENDING | CONFIG_PENDING + config |
| 3 | CONFIG_PENDING | READY | READY (observers notified: IAS fragment created) |

### Scenario 3: Unassign
Participant removed from formation. Observers are notified (e.g. `FragmentLifecycleObserver` deletes all fragments for the tenant).

| Notification | operation | receiverTenant.state | Response |
|--------------|-----------|---------------------|----------|
| 1 | unassign | DELETING | READY (observers notified: fragments deleted, cleanup done) |
