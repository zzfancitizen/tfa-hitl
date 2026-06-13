import logging
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, Optional

from services import sci_app2app_service
from observers.base import SPIIObserver

logger = logging.getLogger(__name__)

SUPPORTED_FORMATION_TYPE_ID = "d23d9e9a-fd1b-4dcd-b30b-01c4e86f4f8c"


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
processing_locks: Dict[str, datetime] = {}


class SPIIService:
    def __init__(self, observers: list[SPIIObserver] | None = None):
        self._observers = observers or []

    def _notify_assign_ready(
        self, notification_data: Dict[str, Any], partner_config: Dict[str, Any]
    ) -> None:
        for observer in self._observers:
            observer.on_assign_ready(notification_data, partner_config)

    def _notify_unassign(self, notification_data: Dict[str, Any]) -> None:
        for observer in self._observers:
            observer.on_unassign(notification_data)

    async def handle_notification_sync(
        self, tenant_id: str, notification_data: Dict[str, Any]
    ) -> StatusReport:
        context = notification_data.get("context", {})
        receiver = notification_data.get("receiverTenant", {})
        assigned = notification_data.get("assignedTenant", {})

        operation = context.get("operation")
        ucl_assignment_id = str(receiver.get("uclAssignmentId", ""))
        receiver_state = receiver.get("state")
        assigned_state = assigned.get("state", "")
        assigned_config = assigned.get("configuration")

        self._validate(notification_data)

        # Idempotency: prevent duplicate processing
        lock_key = f"{ucl_assignment_id}:{operation}"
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

            if operation == "unassign":
                return self._handle_unassign(ucl_assignment_id, notification_data)

            return self._handle_assign(
                ucl_assignment_id=ucl_assignment_id,
                receiver_state=receiver_state,
                assigned_state=assigned_state,
                assigned_config=assigned_config,
                notification_data=notification_data,
            )
        finally:
            if lock_key in processing_locks:
                del processing_locks[lock_key]

    def _handle_unassign(
        self, ucl_assignment_id: str, notification_data: Dict[str, Any]
    ) -> StatusReport:
        if ucl_assignment_id in assignments_store:
            logger.info(f"Removing assignment {ucl_assignment_id}")
            del assignments_store[ucl_assignment_id]

        # Notify observers (fragment deletion, audit, etc.)
        self._notify_unassign(notification_data)

        return StatusReport(state=AssignmentState.READY)

    def _handle_assign(
        self,
        ucl_assignment_id: str,
        receiver_state: str,
        assigned_state: str,
        assigned_config: Optional[Dict[str, Any]],
        notification_data: Dict[str, Any],
    ) -> StatusReport:
        # Gate: only handle supported formation types
        formation_type_id = str(
            notification_data["context"].get("uclFormationTypeId", "")
        )
        if formation_type_id != SUPPORTED_FORMATION_TYPE_ID:
            raise ValidationError(
                f"Unsupported formation type: {formation_type_id}"
            )

        # Step 1: receiver INITIAL/ERROR, assigned INITIAL/CONFIG_PENDING/""
        if receiver_state in ["INITIAL", "ERROR"] and assigned_state in [
            "INITIAL",
            "CONFIG_PENDING",
            "",
        ]:
            config = sci_app2app_service.handle_initial(notification_data)

            assignments_store[ucl_assignment_id] = {
                "ucl_assignment_id": ucl_assignment_id,
                "ucl_formation_id": str(
                    notification_data["context"].get("uclFormationId", "")
                ),
                "ucl_formation_type_id": formation_type_id,
                "state": AssignmentState.CONFIG_PENDING.value,
                "step": 1,
                "sent_configuration": config,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }

            logger.info(
                f"Assignment {ucl_assignment_id} Step 1: Sending config, state=CONFIG_PENDING"
            )
            return StatusReport(
                state=AssignmentState.CONFIG_PENDING, configuration=config
            )

        # Step 2: receiver CONFIG_PENDING/ERROR, assigned READY
        if receiver_state in ["CONFIG_PENDING", "ERROR"] and assigned_state == "READY":
            partner_config = sci_app2app_service.handle_config_pending(
                notification_data
            )

            # Notify observers (fragment creation: IAS)
            self._notify_assign_ready(notification_data, partner_config)

            assignment = assignments_store.get(ucl_assignment_id, {})
            assignment.update(
                {
                    "state": AssignmentState.READY.value,
                    "step": 2,
                    "received_configuration": assigned_config,
                    "partner_config": partner_config,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                }
            )
            assignments_store[ucl_assignment_id] = assignment

            logger.info(
                f"Assignment {ucl_assignment_id} Step 2: Config received, state=READY"
            )
            return StatusReport(state=AssignmentState.READY)

        # Unexpected state combination
        logger.warning(
            f"Unexpected state combination: receiver={receiver_state}, "
            f"assigned={assigned_state}"
        )
        return StatusReport(state=AssignmentState.CONFIG_PENDING)

    def _validate(self, data: Dict[str, Any]) -> None:
        context = data.get("context", {})
        receiver = data.get("receiverTenant", {})

        if not context:
            raise ValidationError("context cannot be empty")
        if not receiver:
            raise ValidationError("receiverTenant cannot be empty")
        if not context.get("operation"):
            raise ValidationError("context.operation is required")
        if context.get("operation") not in ["assign", "unassign"]:
            raise ValidationError("context.operation must be 'assign' or 'unassign'")
        if not receiver.get("uclAssignmentId"):
            raise ValidationError("receiverTenant.uclAssignmentId is required")
        if not receiver.get("state"):
            raise ValidationError("receiverTenant.state is required")

    def get_assignment(self, ucl_assignment_id: str) -> Optional[Dict[str, Any]]:
        return assignments_store.get(ucl_assignment_id)

    def list_assignments(self) -> Dict[str, Dict[str, Any]]:
        return assignments_store.copy()
