from __future__ import annotations

import asyncio
import unittest

from app.core.dedup import RequestDeduplicator


class TestRequestDeduplicatorCheck(unittest.IsolatedAsyncioTestCase):
    async def test_new_request_returns_none(self) -> None:
        dedup = RequestDeduplicator()
        result = await dedup.check("req-1", tenant_id="t")
        self.assertIsNone(result)

    async def test_duplicate_returns_cached_after_complete(self) -> None:
        dedup = RequestDeduplicator()
        await dedup.check("req-1", tenant_id="t")
        dedup.register("req-1", tenant_id="t")
        cached_messages = [
            {"type": "http.response.start", "status": 200},
            {"type": "http.response.body", "body": b'{"result":"ok"}'},
        ]
        dedup.complete("req-1", cached_messages, tenant_id="t")

        result = await dedup.check("req-1", tenant_id="t")
        self.assertIsNotNone(result)
        self.assertEqual(result, cached_messages)

    async def test_expired_result_returns_none(self) -> None:
        dedup = RequestDeduplicator(result_ttl=0.01)
        await dedup.check("req-1", tenant_id="t")
        dedup.register("req-1", tenant_id="t")
        dedup.complete(
            "req-1",
            [{"type": "http.response.body", "body": b"data"}],
            tenant_id="t",
        )
        await asyncio.sleep(0.02)

        result = await dedup.check("req-1", tenant_id="t")
        self.assertIsNone(result)

    async def test_multiple_users_independent(self) -> None:
        dedup = RequestDeduplicator()

        result_a = await dedup.check("user-a-req", tenant_id="t")
        result_b = await dedup.check("user-b-req", tenant_id="t")
        self.assertIsNone(result_a)
        self.assertIsNone(result_b)

        dedup.register("user-a-req", tenant_id="t")
        dedup.register("user-b-req", tenant_id="t")

        dedup.complete(
            "user-a-req",
            [{"type": "http.response.body", "body": b"a"}],
            tenant_id="t",
        )
        dedup.complete(
            "user-b-req",
            [{"type": "http.response.body", "body": b"b"}],
            tenant_id="t",
        )

        cached_a = await dedup.check("user-a-req", tenant_id="t")
        cached_b = await dedup.check("user-b-req", tenant_id="t")
        self.assertEqual(cached_a[0]["body"], b"a")
        self.assertEqual(cached_b[0]["body"], b"b")


class TestRequestDeduplicatorInflight(unittest.IsolatedAsyncioTestCase):
    async def test_duplicate_waits_for_inflight(self) -> None:
        dedup = RequestDeduplicator()
        await dedup.check("req-1", tenant_id="t")
        dedup.register("req-1", tenant_id="t")

        cached_messages = [
            {"type": "http.response.body", "body": b"result"},
        ]

        async def complete_after_delay() -> None:
            await asyncio.sleep(0.05)
            dedup.complete("req-1", cached_messages, tenant_id="t")

        asyncio.create_task(complete_after_delay())

        result = await dedup.check("req-1", tenant_id="t")
        self.assertIsNotNone(result)
        self.assertEqual(result, cached_messages)

    async def test_wait_timeout_returns_none(self) -> None:
        dedup = RequestDeduplicator(wait_timeout=0.05)
        await dedup.check("req-1", tenant_id="t")
        dedup.register("req-1", tenant_id="t")

        result = await dedup.check("req-1", tenant_id="t")
        self.assertIsNone(result)

    async def test_complete_with_none_signals_waiters(self) -> None:
        dedup = RequestDeduplicator()
        await dedup.check("req-1", tenant_id="t")
        dedup.register("req-1", tenant_id="t")

        async def complete_with_none() -> None:
            await asyncio.sleep(0.02)
            dedup.complete("req-1", None, tenant_id="t")

        asyncio.create_task(complete_with_none())

        result = await dedup.check("req-1", tenant_id="t")
        self.assertIsNone(result)


class TestRequestDeduplicatorRegister(unittest.IsolatedAsyncioTestCase):
    async def test_register_creates_event(self) -> None:
        dedup = RequestDeduplicator()
        dedup.register("req-1", tenant_id="t")
        self.assertIn(("t", "req-1"), dedup._inflight)

    async def test_complete_removes_inflight(self) -> None:
        dedup = RequestDeduplicator()
        dedup.register("req-1", tenant_id="t")
        dedup.complete(
            "req-1",
            [{"type": "http.response.body", "body": b"ok"}],
            tenant_id="t",
        )
        self.assertNotIn(("t", "req-1"), dedup._inflight)
        self.assertIn(("t", "req-1"), dedup._results)


class TestRequestDeduplicatorTenantIsolation(unittest.IsolatedAsyncioTestCase):
    """Review S1 (CRITICAL → HIGH): RequestDeduplicator must scope cached
    responses by tenant. Two tenants posting message/send with the same
    JSON-RPC id (e.g. id=1, the JSON-RPC default) within the TTL window
    must NOT receive each other's responses.
    """

    async def test_same_jsonrpc_id_different_tenants_do_not_collide(self) -> None:
        dedup = RequestDeduplicator()

        cached_a = [{"type": "http.response.body", "body": b"tenant-a-secret"}]
        cached_b = [{"type": "http.response.body", "body": b"tenant-b-secret"}]

        await dedup.check("1", tenant_id="tenant-a")
        dedup.register("1", tenant_id="tenant-a")
        dedup.complete("1", cached_a, tenant_id="tenant-a")

        result_b = await dedup.check("1", tenant_id="tenant-b")
        self.assertIsNone(
            result_b,
            "Cross-tenant leak: tenant-b received tenant-a's cached response",
        )

        dedup.register("1", tenant_id="tenant-b")
        dedup.complete("1", cached_b, tenant_id="tenant-b")

        replay_a = await dedup.check("1", tenant_id="tenant-a")
        replay_b = await dedup.check("1", tenant_id="tenant-b")
        self.assertEqual(replay_a, cached_a)
        self.assertEqual(replay_b, cached_b)

    async def test_anonymous_requests_share_one_bucket(self) -> None:
        dedup = RequestDeduplicator()
        cached = [{"type": "http.response.body", "body": b"anon"}]

        await dedup.check("1", tenant_id=None)
        dedup.register("1", tenant_id=None)
        dedup.complete("1", cached, tenant_id=None)

        result = await dedup.check("1", tenant_id=None)
        self.assertEqual(result, cached)

    async def test_anonymous_does_not_leak_to_authenticated(self) -> None:
        dedup = RequestDeduplicator()
        cached_anon = [{"type": "http.response.body", "body": b"anon"}]

        await dedup.check("1", tenant_id=None)
        dedup.register("1", tenant_id=None)
        dedup.complete("1", cached_anon, tenant_id=None)

        result_authenticated = await dedup.check("1", tenant_id="tenant-x")
        self.assertIsNone(result_authenticated)

    async def test_inflight_wait_is_tenant_scoped(self) -> None:
        dedup = RequestDeduplicator()

        await dedup.check("1", tenant_id="tenant-a")
        dedup.register("1", tenant_id="tenant-a")

        result_b = await dedup.check("1", tenant_id="tenant-b")
        self.assertIsNone(
            result_b,
            "Tenant-b should NOT wait on tenant-a's in-flight request",
        )


if __name__ == "__main__":
    unittest.main()
