from __future__ import annotations

import asyncio
import contextlib
import logging

from a2a.server.agent_execution import AgentExecutor as BaseAgentExecutor  # noqa: F811
from a2a.server.agent_execution import RequestContext
from a2a.server.events import EventQueue
from a2a.server.tasks import TaskUpdater
from a2a.types import (
    InternalError,
    Part,
    TaskState,
    TextPart,
    UnsupportedOperationError,
)
from a2a.utils import new_agent_text_message, new_task
from a2a.utils.errors import ServerError

from app.common.types import AgentStatus
from app.supervisor.agent import SupervisorAgent

logger = logging.getLogger(__name__)

try:
    from sap_cloud_sdk.core.telemetry import set_tenant_id
    from sap_cloud_sdk.ias import IASTokenError, parse_token
except ImportError:
    set_tenant_id = None  # type: ignore[assignment]
    parse_token = None  # type: ignore[assignment]
    IASTokenError = Exception  # type: ignore[assignment,misc]

_STATUS_TO_TASKSTATE: dict[AgentStatus, TaskState] = {
    AgentStatus.awaiting_input: TaskState.input_required,
    AgentStatus.await_confirm: TaskState.input_required,
    AgentStatus.error: TaskState.failed,
}


_HEARTBEAT_MESSAGE = "Still in progress..."


def _set_tenant_from_request(context: RequestContext) -> None:
    if set_tenant_id is None or parse_token is None:
        return
    call_ctx = getattr(context, "call_context", None)
    if call_ctx is None:
        return
    state = getattr(call_ctx, "state", None) or {}
    headers = state.get("headers") or {}
    auth = headers.get("authorization") or headers.get("Authorization")
    if not auth:
        return
    try:
        claims = parse_token(auth)
    except IASTokenError as e:
        logger.debug("IAS token parse failed; skipping tenant id: %s", e)
        return
    tenant_id = getattr(claims, "sap_gtid", None)
    if tenant_id:
        set_tenant_id(tenant_id)


def _extract_metering_context(
    context: RequestContext,
) -> tuple[object | None, str]:
    origin = "unknown"
    claims: object | None = None

    call_ctx = getattr(context, "call_context", None)
    if call_ctx is None:
        return claims, origin
    state = getattr(call_ctx, "state", None)
    if not isinstance(state, dict):
        return claims, origin
    headers = state.get("headers")
    if not isinstance(headers, dict):
        return claims, origin
    origin_value = (
        headers.get("x-sap-origin")
        or headers.get("X-Sap-Origin")
        or headers.get("X-SAP-Origin")
    )
    if isinstance(origin_value, str) and origin_value:
        origin = origin_value
    if parse_token is not None:
        auth = headers.get("authorization") or headers.get("Authorization")
        if isinstance(auth, str) and auth:
            try:
                claims = parse_token(auth)
            except Exception as e:
                logger.debug("[METERING] token parse failed; claims=None: %s", e)
    return claims, origin


async def _publish_observer_response(
    content: str, context_id: str, task_id: str
) -> None:
    from app.core.observer_bus import (
        ObserverEvent,
        extract_sender_from_context_id,
        is_external_request,
        observer_bus,
    )

    if not is_external_request.get(False):
        return
    if not observer_bus.has_subscribers:
        return
    event = ObserverEvent(
        event_type="external-response",
        context_id=context_id,
        text=content,
        task_id=task_id,
        sender=extract_sender_from_context_id(context_id),
    )
    await observer_bus.publish(event)


async def _heartbeat_loop(
    updater: TaskUpdater,
    context_id: str,
    task_id: str,
    interval: float,
) -> None:
    try:
        while True:
            await asyncio.sleep(interval)
            await updater.update_status(
                TaskState.working,
                new_agent_text_message(_HEARTBEAT_MESSAGE, context_id, task_id),
            )
    except asyncio.CancelledError:
        return


class AgentExecutor(BaseAgentExecutor):
    def __init__(self, *, heartbeat_interval: float = 5.0) -> None:
        self._agent: SupervisorAgent | None = None
        self._heartbeat_interval = heartbeat_interval
        from app.core.observability import register_fallback_callbacks

        register_fallback_callbacks()

    @property
    def agent(self) -> SupervisorAgent:
        if self._agent is None:
            self._agent = SupervisorAgent()
        return self._agent

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        import time

        from app.core.metering import (
            get_metering_context,
            report_step_count,
            reset_metering_context,
            reset_step_counter,
            set_metering_context,
        )

        _set_tenant_from_request(context)
        claims, origin = _extract_metering_context(context)
        set_metering_context(claims=claims, origin=origin)
        reset_step_counter()
        logger.info(
            "[METERING] Context set - origin=%s, has_claims=%s",
            origin,
            claims is not None,
        )

        query = context.get_user_input()
        task = context.current_task
        if not task:
            task = new_task(context.message)
            await event_queue.enqueue_event(task)
        logger.info(
            "request.received",
            extra={
                "context_id": task.context_id,
                "task_id": task.id,
                "user_input": query[:500] if query else "",
            },
        )

        updater = TaskUpdater(event_queue, task.id, task.context_id)
        await updater.update_status(
            TaskState.working,
            new_agent_text_message(
                "Processing your request...", task.context_id, task.id
            ),
        )
        interval = getattr(self, "_heartbeat_interval", 30.0)
        heartbeat: asyncio.Task[None] | None = None
        request_start = time.perf_counter()
        final_status = "unknown"
        try:
            from app.core.observability import track_operation

            async with track_operation(
                "request_lifecycle",
                operation=None,
                context_id=task.context_id,
                task_id=task.id,
            ):
                heartbeat = asyncio.create_task(
                    _heartbeat_loop(updater, task.context_id, task.id, interval)
                )
                async for item in self.agent.stream(query, task.context_id):
                    heartbeat.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await heartbeat
                    status = AgentStatus(item["status"])
                    if status == AgentStatus.working:
                        await updater.update_status(
                            TaskState.working,
                            new_agent_text_message(
                                item["content"], task.context_id, task.id
                            ),
                        )
                    elif status == AgentStatus.completed:
                        await updater.add_artifact(
                            [Part(root=TextPart(text=item["content"]))],
                            name="agent_result",
                        )
                        await updater.complete(
                            new_agent_text_message(
                                item["content"], task.context_id, task.id
                            )
                        )
                        await _publish_observer_response(
                            item["content"], task.context_id, task.id
                        )
                        final_status = "completed"
                        logger.info(
                            "request.completed",
                            extra={
                                "context_id": task.context_id,
                                "task_id": task.id,
                                "status": "completed",
                            },
                        )
                        break
                    elif status in _STATUS_TO_TASKSTATE:
                        await updater.update_status(
                            _STATUS_TO_TASKSTATE[status],
                            new_agent_text_message(
                                item["content"], task.context_id, task.id
                            ),
                            final=True,
                        )
                        await _publish_observer_response(
                            item["content"], task.context_id, task.id
                        )
                        final_status = status.value
                        break
                    else:
                        await updater.complete()
                        final_status = "completed"
                        break
                    heartbeat = asyncio.create_task(
                        _heartbeat_loop(updater, task.context_id, task.id, interval)
                    )
        except asyncio.CancelledError:
            final_status = "cancelled"
            raise
        except Exception as e:
            final_status = "failed"
            logger.error(
                "request.failed",
                extra={
                    "context_id": task.context_id,
                    "task_id": task.id,
                    "error": str(e),
                },
            )
            raise ServerError(error=InternalError()) from e
        finally:
            if heartbeat and not heartbeat.done():
                heartbeat.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await heartbeat
            try:
                ctx = get_metering_context()
                report_step_count(claims=ctx.claims, origin=ctx.origin)
            except Exception as e:
                logger.warning("[METERING] Failed to report step count: %s", e)
            reset_metering_context()
            reset_step_counter()
            self._log_run_summary(
                context_id=task.context_id,
                task_id=task.id,
                status=final_status,
                start_time=request_start,
            )

    def _log_run_summary(
        self,
        *,
        context_id: str,
        task_id: str,
        status: str,
        start_time: float,
    ) -> None:
        import time

        from app.core.token_usage import (
            LlmTokenUsageSummary,
            get_global_usage_summary,
        )

        duration_ms = (time.perf_counter() - start_time) * 1000
        supervisor = self._agent
        summary = get_global_usage_summary()
        if summary.llm_call_count == 0:
            raw = getattr(supervisor, "_last_run_usage", None)
            if isinstance(raw, LlmTokenUsageSummary):
                summary = raw
        raw_tc_var = supervisor._tool_call_count_var
        raw_tc = raw_tc_var.get()
        tool_call_count = raw_tc if isinstance(raw_tc, int) else 0
        logger.info(
            "agent.run.summary",
            extra={
                "context_id": context_id,
                "task_id": task_id,
                "status": status,
                "duration_ms": f"{duration_ms:.1f}",
                "total_llm_call_count": summary.llm_call_count,
                "total_tool_call_count": tool_call_count,
                "total_prompt_tokens": summary.total_prompt_tokens,
                "total_completion_tokens": summary.total_completion_tokens,
                "total_tokens": summary.total_tokens,
                "total_cost_usd": f"{summary.total_cost_usd:.6f}",
            },
        )

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        task_id = context.current_task and context.current_task.id
        logger.info("request.cancelled", extra={"task_id": task_id})
        raise ServerError(error=UnsupportedOperationError())
