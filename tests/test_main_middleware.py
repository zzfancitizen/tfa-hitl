from __future__ import annotations

import unittest


class IASMiddlewareRegistrationTests(unittest.TestCase):
    """Tests that the IAS telemetry middleware is registered on the app (G2).

    StarletteIASTelemetryMiddleware is a coordinator class — it has no ASGI
    __call__. Its .register() method adds the actual ASGI-compliant inner
    middleware (_IASMiddleware, a BaseHTTPMiddleware) to the app. The build
    flow must call .register(), NOT app.add_middleware(StarletteIASTelemetryMiddleware).
    """

    def test_build_app_registers_inner_ias_basehttp_middleware(self) -> None:
        from app.main import build_app

        app = build_app(host="127.0.0.1", port=0)

        middleware_classes = [m.cls.__name__ for m in app.user_middleware]
        self.assertIn("_IASMiddleware", middleware_classes)
        self.assertNotIn(
            "StarletteIASTelemetryMiddleware",
            middleware_classes,
            "StarletteIASTelemetryMiddleware must not be on the ASGI stack — "
            "it is not a callable middleware. Use .register() instead.",
        )

    def test_build_app_registers_a2a_raw_body_middleware(self) -> None:
        from app.main import A2ARawBodyLoggerASGI, build_app

        app = build_app(host="127.0.0.1", port=0)

        middleware_classes = [m.cls for m in app.user_middleware]
        self.assertIn(A2ARawBodyLoggerASGI, middleware_classes)

    def test_built_app_is_callable_after_ias_registration(self) -> None:
        """Regression test for 500 caused by 'StarletteIASTelemetryMiddleware
        object is not callable' when the outer A2ARawBodyLoggerASGI invokes
        the next ASGI app in the stack."""
        import asyncio

        from app.main import build_app

        app = build_app(host="127.0.0.1", port=0)

        async def _run() -> None:
            sent: list[dict[str, object]] = []

            async def receive() -> dict[str, object]:
                return {"type": "lifespan.startup"}

            async def send(message: dict[str, object]) -> None:
                sent.append(message)

            scope = {"type": "lifespan"}
            try:
                await asyncio.wait_for(app(scope, receive, send), timeout=2.0)
            except asyncio.TimeoutError:
                pass

        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
