from __future__ import annotations

import logging
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import httpx

from a2a.server.tasks import InMemoryPushNotificationConfigStore
from a2a.types import PushNotificationConfig, Task


def _make_task(task_id: str = "task-1") -> MagicMock:
    task = MagicMock(spec=Task)
    task.id = task_id
    task.model_dump.return_value = {"id": task_id, "status": {"state": "working"}}
    return task


class LoggingPushNotificationSenderTests(unittest.IsolatedAsyncioTestCase):
    """Tests for the logging-enhanced push notification sender."""

    async def asyncSetUp(self) -> None:
        self.config_store = InMemoryPushNotificationConfigStore()
        self.mock_client = AsyncMock(spec=httpx.AsyncClient)

    async def test_send_notification_logs_success(self) -> None:
        from app.core.push_notification import LoggingPushNotificationSender

        sender = LoggingPushNotificationSender(
            httpx_client=self.mock_client,
            config_store=self.config_store,
        )

        task = _make_task("task-success")
        await self.config_store.set_info(
            "task-success",
            PushNotificationConfig(url="https://callback.example.com/notify"),
        )

        response = MagicMock(spec=httpx.Response)
        response.status_code = 200
        response.raise_for_status = MagicMock()
        self.mock_client.post = AsyncMock(return_value=response)

        with self.assertLogs("app.core.push_notification", level="INFO") as cm:
            await sender.send_notification(task)

        info_messages = [r for r in cm.records if r.levelno == logging.INFO]
        self.assertTrue(
            any(r.msg == "push.send" for r in info_messages),
            f"Expected 'push.send' INFO log, got: {[r.msg for r in info_messages]}",
        )

        push_log = next(r for r in info_messages if r.msg == "push.send")
        self.assertEqual(push_log.task_id, "task-success")  # type: ignore[attr-defined]
        self.assertEqual(push_log.url, "https://callback.example.com/notify")  # type: ignore[attr-defined]

    async def test_send_notification_logs_failure(self) -> None:
        from app.core.push_notification import LoggingPushNotificationSender

        sender = LoggingPushNotificationSender(
            httpx_client=self.mock_client,
            config_store=self.config_store,
        )

        task = _make_task("task-fail")
        await self.config_store.set_info(
            "task-fail",
            PushNotificationConfig(url="https://callback.example.com/fail"),
        )

        self.mock_client.post = AsyncMock(
            side_effect=httpx.HTTPStatusError(
                "503 Service Unavailable",
                request=MagicMock(),
                response=MagicMock(status_code=503),
            )
        )

        with self.assertLogs("app.core.push_notification", level="ERROR") as cm:
            await sender.send_notification(task)

        error_messages = [r for r in cm.records if r.levelno == logging.ERROR]
        self.assertTrue(
            any(r.msg == "push.send.failed" for r in error_messages),
            f"Expected 'push.send.failed' ERROR log, got: {[r.msg for r in error_messages]}",
        )

        fail_log = next(r for r in error_messages if r.msg == "push.send.failed")
        self.assertEqual(fail_log.task_id, "task-fail")  # type: ignore[attr-defined]
        self.assertEqual(fail_log.url, "https://callback.example.com/fail")  # type: ignore[attr-defined]
        self.assertIn("error", fail_log.__dict__)

    async def test_send_notification_skips_when_no_config(self) -> None:
        from app.core.push_notification import LoggingPushNotificationSender

        sender = LoggingPushNotificationSender(
            httpx_client=self.mock_client,
            config_store=self.config_store,
        )

        task = _make_task("task-no-config")

        await sender.send_notification(task)

        self.mock_client.post.assert_not_called()


class ServerWiringTests(unittest.TestCase):
    """Tests for push notification wiring in main.py server setup."""

    @patch("app.main.AgentExecutor")
    def test_agent_card_declares_push_notifications_enabled(
        self, _mock_executor: MagicMock
    ) -> None:
        from app.main import main

        with (
            patch("app.main.uvicorn") as mock_uvicorn,
            patch(
                "app.main.AgentCard",
                wraps=__import__("a2a.types", fromlist=["AgentCard"]).AgentCard,
            ) as mock_card_cls,
        ):
            mock_uvicorn.run = MagicMock()

            from click.testing import CliRunner

            runner = CliRunner()
            runner.invoke(main, ["--host", "127.0.0.1", "--port", "9999"])

            mock_card_cls.assert_called_once()
            call_kwargs = mock_card_cls.call_args[1]
            capabilities = call_kwargs.get("capabilities")
            self.assertIsNotNone(capabilities, "AgentCard should have capabilities")
            self.assertTrue(
                capabilities.push_notifications,
                "AgentCard should declare pushNotifications=True",
            )

    @patch("app.main.AgentExecutor")
    def test_handler_constructed_with_push_stores(
        self, _mock_executor: MagicMock
    ) -> None:
        with (
            patch("app.main.DefaultRequestHandler") as mock_handler_cls,
            patch("app.main.uvicorn") as mock_uvicorn,
        ):
            mock_uvicorn.run = MagicMock()

            from click.testing import CliRunner

            from app.main import main

            runner = CliRunner()
            runner.invoke(main, ["--host", "127.0.0.1", "--port", "9999"])

            mock_handler_cls.assert_called_once()
            call_kwargs = mock_handler_cls.call_args[1]
            self.assertIn("push_config_store", call_kwargs)
            self.assertIn("push_sender", call_kwargs)
            self.assertIsNotNone(call_kwargs["push_config_store"])
            self.assertIsNotNone(call_kwargs["push_sender"])


if __name__ == "__main__":
    unittest.main()
