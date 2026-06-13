from __future__ import annotations

import logging

import httpx

from a2a.server.tasks import (
    BasePushNotificationSender,
    PushNotificationConfigStore,
)
from a2a.types import PushNotificationConfig, Task

from app.core.observability import track_operation

logger = logging.getLogger(__name__)


class LoggingPushNotificationSender(BasePushNotificationSender):
    """Push notification sender with structured logging and OTel tracing."""

    def __init__(
        self,
        httpx_client: httpx.AsyncClient,
        config_store: PushNotificationConfigStore,
    ) -> None:
        super().__init__(httpx_client=httpx_client, config_store=config_store)

    async def send_notification(self, task: Task) -> None:
        push_configs = await self._config_store.get_info(task.id)
        if not push_configs:
            return

        for push_config in push_configs:
            await self._dispatch_notification(task, push_config)

    async def _dispatch_notification(
        self, task: Task, push_info: PushNotificationConfig
    ) -> bool:
        url = push_info.url
        try:
            async with track_operation(
                "push_notification_send", task_id=task.id, url=url
            ):
                headers: dict[str, str] | None = None
                if push_info.token:
                    headers = {"X-A2A-Notification-Token": push_info.token}
                response = await self._client.post(
                    url,
                    json=task.model_dump(mode="json", exclude_none=True),
                    headers=headers,
                )
                response.raise_for_status()
                logger.info(
                    "push.send",
                    extra={
                        "task_id": task.id,
                        "url": url,
                        "status": response.status_code,
                    },
                )
                return True
        except Exception as exc:
            logger.error(
                "push.send.failed",
                extra={
                    "task_id": task.id,
                    "url": url,
                    "error": str(exc),
                },
            )
            return False
