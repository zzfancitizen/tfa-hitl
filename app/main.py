from __future__ import annotations

# CRITICAL: Load env vars FIRST, before any other imports
import logging
import os
import sys

from dotenv import load_dotenv

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

load_dotenv(os.path.join(os.path.dirname(__file__), ".env.local"))

# Install logging handler BEFORE creating _startup_logger and before any
# top-level _startup_logger.* calls fire. Without this, Python silently
# drops INFO records from a handler-less logger and import-time diagnostics
# (Dynatrace gating, auto_instrument result, appfnd_collector_endpoint)
# never reach pod logs.
from app.logging_config import StructuredFormatter  # noqa: E402

_handler = logging.StreamHandler()
_handler.setFormatter(StructuredFormatter())
_root_logger = logging.getLogger()
_root_logger.setLevel(
    getattr(logging, os.environ.get("LOG_LEVEL", "INFO").upper(), logging.INFO)
)
_root_logger.addHandler(_handler)

_startup_logger = logging.getLogger("startup")

try:
    import wrapt
except ImportError:
    wrapt = None  # type: ignore[assignment]


def _log_wrapt_diagnostics() -> None:
    if wrapt is None:
        _startup_logger.info("wrapt.diagnostics.unavailable")
        return
    import inspect

    fn = getattr(wrapt, "wrap_function_wrapper", None)
    version = getattr(wrapt, "__version__", "unknown")
    try:
        signature = str(inspect.signature(fn)) if fn else "missing"
    except (TypeError, ValueError):
        signature = "unintrospectable"
    try:
        source = inspect.getsourcefile(fn) if fn else "missing"
    except TypeError:
        source = "builtin"
    _startup_logger.info(
        "wrapt.diagnostics",
        extra={
            "wrapt_version": version,
            "wrap_function_wrapper_signature": signature,
            "wrap_function_wrapper_source": source or "unknown",
        },
    )


def _resolve_dynatrace_otlp_endpoint(dynatrace_url: str) -> str:
    base = dynatrace_url.strip().rstrip("/")
    canonical_suffix = "/api/v2/otlp/v1/traces"
    if base.endswith(canonical_suffix):
        return base
    if base.endswith("/api/v2/otlp"):
        return f"{base}/v1/traces"
    return f"{base}{canonical_suffix}"


def configure_dynatrace_exporter() -> bool:
    """Attach a Dynatrace OTLP exporter to the active OpenTelemetry TracerProvider.

    Must be called AFTER `auto_instrument()` so that the SDK/Traceloop has
    already installed its TracerProvider. This function does NOT call
    `set_tracer_provider`; it only adds a `BatchSpanProcessor` wrapping an
    OTLP exporter so spans flow to Dynatrace alongside any other configured
    destinations. Resource attributes (service name, etc.) are owned by the
    SDK and not overwritten here.
    """
    if os.environ.get("DYNATRACE_EXPORTER_ENABLED", "").strip().lower() != "true":
        _startup_logger.info(
            "DYNATRACE_EXPORTER_ENABLED is not 'true'; Dynatrace exporter is gated off."
        )
        return False

    dynatrace_url = os.environ.get("DYNATRACE_URL")
    dynatrace_token = os.environ.get("DYNATRACE_API_TOKEN")

    if not dynatrace_url:
        _startup_logger.info(
            "DYNATRACE_URL not set. Traces will not be exported to Dynatrace."
        )
        return False

    if not dynatrace_token:
        _startup_logger.error(
            "DYNATRACE_URL is set but DYNATRACE_API_TOKEN is missing; "
            "skipping Dynatrace exporter to avoid unauthenticated 401 retry storms."
        )
        return False

    otlp_endpoint = _resolve_dynatrace_otlp_endpoint(dynatrace_url)
    headers = {
        "Authorization": f"Api-Token {dynatrace_token}",
        "Content-Type": "application/x-protobuf",
    }

    try:
        from opentelemetry import trace
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
            OTLPSpanExporter,
        )

        provider = trace.get_tracer_provider()
        if not isinstance(provider, TracerProvider):
            _startup_logger.warning(
                "Active TracerProvider is %s; Dynatrace exporter cannot be attached.",
                type(provider).__name__,
            )
            return False

        provider.add_span_processor(
            BatchSpanProcessor(
                OTLPSpanExporter(endpoint=otlp_endpoint, headers=headers)
            )
        )
        _startup_logger.info(
            "Dynatrace OTLP exporter attached to active provider: %s", otlp_endpoint
        )
        return True

    except ImportError as e:
        _startup_logger.warning("OpenTelemetry OTLP exporter not available: %s", e)
        return False
    except Exception as e:
        _startup_logger.error("Failed to configure Dynatrace exporter: %s", e)
        return False


# CRITICAL: Initialize OpenTelemetry auto-instrumentation BEFORE importing AI frameworks
# This enables automatic tracing of LiteLLM, LangChain, and other AI framework calls.
# Dynatrace exporter is then attached to the SDK-managed TracerProvider so spans
# flow to Dynatrace without overwriting the SDK's resource attributes (service name).
# See: sap-agent-instrumentation skill for details
try:
    from sap_cloud_sdk.core.telemetry import auto_instrument
except ImportError:
    _TELEMETRY_AVAILABLE = False
    _startup_logger.warning(
        "OpenTelemetry auto-instrumentation not available. Telemetry will be disabled."
    )
else:
    _log_wrapt_diagnostics()
    try:
        auto_instrument()
        _TELEMETRY_AVAILABLE = True
        _startup_logger.info("auto_instrument() completed successfully")
        # Configure your traces/metrics/logs with this url.
        appfnd_collector_endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
        _startup_logger.info("appfnd_collector_endpoint: %s", appfnd_collector_endpoint)
    except Exception as e:  # noqa: BLE001 - intentional: any init failure must not crash startup
        _TELEMETRY_AVAILABLE = False
        _startup_logger.warning(
            "auto_instrument() failed (%s); telemetry will be disabled.", e
        )

# Attach Dynatrace exporter AFTER auto_instrument() so we mutate the live provider
# rather than racing the SDK to install our own.
_DYNATRACE_CONFIGURED = configure_dynatrace_exporter()

try:
    from sap_cloud_sdk.core.telemetry.middleware import (
        StarletteIASTelemetryMiddleware,
    )

    _IAS_MIDDLEWARE_AVAILABLE = True
except ImportError:
    StarletteIASTelemetryMiddleware = None  # type: ignore[assignment,misc]
    _IAS_MIDDLEWARE_AVAILABLE = False
    _startup_logger.warning(
        "StarletteIASTelemetryMiddleware not available. Tenant attribution will be disabled."
    )


from sap_cloud_sdk.aicore import set_aicore_config  # noqa: E402

set_aicore_config()


import asyncio  # noqa: E402
import click  # noqa: E402
import httpx  # noqa: E402
import uvicorn  # noqa: E402
from collections.abc import AsyncIterator, Awaitable, Callable  # noqa: E402
from contextlib import asynccontextmanager  # noqa: E402
from a2a.server.apps import A2AStarletteApplication  # noqa: E402
from a2a.server.request_handlers import DefaultRequestHandler  # noqa: E402
from a2a.server.tasks import InMemoryPushNotificationConfigStore  # noqa: E402
from a2a.server.tasks import InMemoryTaskStore  # noqa: E402
from a2a.types import AgentCapabilities, AgentCard, AgentSkill  # noqa: E402
from starlette.applications import Starlette  # noqa: E402
from starlette.requests import Request  # noqa: E402
from starlette.responses import JSONResponse, StreamingResponse  # noqa: E402
from starlette.routing import Route  # noqa: E402
from starlette.types import Receive, Scope, Send  # noqa: E402

import json as _json  # noqa: E402

from app.agent_card import load_and_enrich_agent_card  # noqa: E402
from app.agent_executor import AgentExecutor  # noqa: E402
from app.core.dedup import RequestDeduplicator  # noqa: E402
from app.core.observer_bus import ObserverEvent  # noqa: E402
from app.core.observer_bus import extract_sender_from_context_id  # noqa: E402
from app.core.observer_bus import is_external_request  # noqa: E402
from app.core.observer_bus import observer_bus  # noqa: E402
from app.core.push_notification import LoggingPushNotificationSender  # noqa: E402
from app.ord import create_ord_routes  # noqa: E402

try:
    from sap_cloud_sdk.ias import IASTokenError, parse_token  # noqa: E402
except ImportError:
    parse_token = None  # type: ignore[assignment]
    IASTokenError = Exception  # type: ignore[misc,assignment]

_dedup = RequestDeduplicator()


def _resolve_tenant_id_from_scope(scope: Scope) -> str | None:
    """Best-effort tenant-id resolution from the ASGI scope's Authorization header.

    Returns the IAS ``sap_gtid`` claim string, or None if the SDK is unavailable,
    the header is missing, or token parsing fails. Used by dedup to scope cache
    entries so two tenants can never receive each other's cached response.
    See review S1.
    """
    if parse_token is None:
        return None
    auth_bytes = _get_header(scope, b"authorization") or _get_header(
        scope, b"Authorization"
    )
    if not auth_bytes:
        return None
    try:
        auth = auth_bytes.decode("latin-1")
    except UnicodeDecodeError:
        return None
    try:
        claims = parse_token(auth)
    except IASTokenError:
        return None
    except Exception:
        return None
    tenant_id = getattr(claims, "sap_gtid", None)
    return str(tenant_id) if tenant_id else None


def _extract_text_from_parts(parts: list[dict[str, object]]) -> str:
    return "\n".join(
        str(p.get("text", ""))
        for p in parts
        if p.get("kind") == "text" and p.get("text")
    )


def _get_header(scope: Scope, name: bytes) -> bytes | None:
    for key, value in scope.get("headers", []):
        if key == name:
            return value
    return None


class A2ARawBodyLoggerASGI:
    """Raw ASGI middleware that logs JSON-RPC bodies and deduplicates message/send.

    For message/send: if the same JSON-RPC id is already in-flight, waits for
    the original to complete and returns its cached response.
    For message/stream and other methods: passes through without dedup.

    Also detects external (non-UI) A2A requests and publishes observer events.
    """

    def __init__(self, app: Callable[..., Awaitable[None]]) -> None:
        self.app = app

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        if not (
            scope["type"] == "http"
            and scope["path"] == "/"
            and scope["method"] == "POST"
        ):
            await self.app(scope, receive, send)
            return

        body_chunks: list[bytes] = []
        while True:
            msg = await receive()
            chunk = msg.get("body", b"")
            if chunk:
                body_chunks.append(chunk)
            if not msg.get("more_body", False):
                break

        raw_body = b"".join(body_chunks)
        _log = logging.getLogger("a2a.raw")
        _log.debug(
            "a2a.request_received",
            extra={"body_length": len(raw_body)},
        )

        jsonrpc_id: str | None = None
        should_dedup = False
        parsed: dict[str, object] | None = None
        try:
            parsed = _json.loads(raw_body)
            method = parsed.get("method", "")
            raw_id = parsed.get("id")
            if raw_id is not None and method == "message/send":
                jsonrpc_id = str(raw_id)
                should_dedup = True
        except (ValueError, TypeError):
            pass

        source_header = _get_header(scope, b"x-a2a-source")
        is_from_ui = source_header == b"ui"

        if not is_from_ui and parsed:
            is_external_request.set(True)
            params = parsed.get("params", {})
            if isinstance(params, dict) and observer_bus.has_subscribers:
                a2a_msg = params.get("message", {})
                if isinstance(a2a_msg, dict):
                    parts = a2a_msg.get("parts", [])
                    context_id = str(a2a_msg.get("contextId", ""))
                    task_id = a2a_msg.get("taskId")
                    text = (
                        _extract_text_from_parts(parts)
                        if isinstance(parts, list)
                        else ""
                    )
                    sender = extract_sender_from_context_id(context_id)
                    event = ObserverEvent(
                        event_type="external-request",
                        context_id=context_id,
                        text=text,
                        task_id=str(task_id) if task_id else None,
                        sender=sender,
                    )
                    asyncio.ensure_future(observer_bus.publish(event))

        if should_dedup and jsonrpc_id:
            tenant_id = _resolve_tenant_id_from_scope(scope)
            cached = await _dedup.check(jsonrpc_id, tenant_id=tenant_id)
            if cached is not None:
                _log.info("dedup.replay jsonrpc_id=%s", jsonrpc_id)
                for msg in cached:
                    await send(msg)
                return
            _dedup.register(jsonrpc_id, tenant_id=tenant_id)

        replayed = False

        async def replay_receive() -> dict[str, object]:
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": raw_body, "more_body": False}
            return await receive()

        if should_dedup and jsonrpc_id:
            captured: list[dict[str, object]] = []

            async def capturing_send(message: dict[str, object]) -> None:
                captured.append(message)
                await send(message)

            try:
                await self.app(scope, replay_receive, capturing_send)
                _dedup.complete(jsonrpc_id, captured, tenant_id=tenant_id)
            except Exception:
                _dedup.complete(jsonrpc_id, None, tenant_id=tenant_id)
                raise
        else:
            await self.app(scope, replay_receive, send)


async def _observer_sse_generator(
    sub_id: str, iterator: AsyncIterator
) -> AsyncIterator[str]:
    try:
        async for event in iterator:
            yield f"event: observer\ndata: {event.to_json()}\n\n"
    finally:
        await observer_bus.unsubscribe(sub_id)


async def observer_events(request: Request) -> StreamingResponse:
    sub_id, iterator = await observer_bus.subscribe()
    return StreamingResponse(
        _observer_sse_generator(sub_id, iterator),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


logger = logging.getLogger(__name__)

_SERVICE_VERSION = "1.0.0"
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "5000"))


async def health_check(_request: Request) -> JSONResponse:
    return JSONResponse(
        {
            "status": "healthy",
            "service": "treasury-transaction-agent",
            "version": _SERVICE_VERSION,
        }
    )


async def readiness_check(_request: Request) -> JSONResponse:
    return JSONResponse(
        {
            "status": "ready",
            "service": "treasury-transaction-agent",
            "version": _SERVICE_VERSION,
        }
    )


@click.command()
@click.option("--host", default=HOST)
@click.option("--port", default=PORT)
def main(host: str, port: int) -> None:
    app = build_app(host=host, port=port)
    logger.info("Starting A2A server at http://%s:%d", host, port)
    uvicorn.run(app, host=host, port=port)


def build_app(host: str, port: int) -> Starlette:
    # host/port are used solely to build the public agent-card URL when
    # AGENT_PUBLIC_URL is unset; uvicorn binding is configured in main().
    agent_url = os.environ.get("AGENT_PUBLIC_URL") or f"http://{host}:{port}/"
    skills = [
        AgentSkill(
            id="amount-increase-proposal",
            name="Amount Increase Proposal",
            description=(
                "Generate cost-optimized proposals for increasing the nominal amount "
                "on existing SAP TRM treasury instruments (loans, deposits, money market). "
                "Fetches matching deals, ranks by borrowing cost, and presents top options."
            ),
            tags=[
                "treasury",
                "sap-trm",
                "proposal",
                "amount-increase",
                "cost-optimization",
            ],
            examples=[
                "Increase 55A in company 1000/EUR by 500,000 on 2026-06-01",
                "What are the cheapest options to add 100k EUR to our deposit in company 0001?",
                "Give me proposals to increase the amount on product type 60B",
            ],
        ),
        AgentSkill(
            id="amount-increase-execution",
            name="Amount Increase Execution",
            description=(
                "Execute a confirmed amount increase on a SAP TRM treasury instrument. "
                "Two-phase process: validates instrument details, presents confirmation "
                "form, then books the change via SAP OData."
            ),
            tags=[
                "treasury",
                "sap-trm",
                "execution",
                "amount-increase",
                "transaction-booking",
            ],
            examples=[
                "Execute the amount increase we just discussed",
                "Proceed with booking the 500k increase on transaction 1000000000011",
                "Confirm and book the proposed increase",
            ],
        ),
        AgentSkill(
            id="premature-proposal",
            name="Premature Payment Proposal",
            description=(
                "Analyse an existing SAP TRM treasury instrument and determine whether "
                "a premature repayment is possible. Fetches instrument details, computes "
                "the outstanding amount, and presents a summary of the two available "
                "sub-cases: full termination or partial repayment cash flow."
            ),
            tags=[
                "treasury",
                "sap-trm",
                "proposal",
                "premature",
                "early-repayment",
            ],
            examples=[
                "Can I repay transaction 1000000000011 in company 1000 early?",
                "What are my options for early repayment of deal 55A?",
                "Show me the details for a premature close-out of our deposit",
            ],
        ),
        AgentSkill(
            id="premature-execution",
            name="Premature Payment Execution",
            description=(
                "Execute a confirmed premature repayment on a SAP TRM treasury instrument. "
                "Supports full termination (repayment equals outstanding amount) and partial "
                "repayment (creates a repayment cash flow with a user-specified flow type). "
                "Two-phase process: validates instrument details, presents confirmation "
                "form, then books the change via SAP OData."
            ),
            tags=[
                "treasury",
                "sap-trm",
                "execution",
                "premature",
                "early-repayment",
                "termination",
            ],
            examples=[
                "Terminate transaction 1000000000011 in company 1000 on 2026-06-15",
                "Repay 500,000 EUR early on deal 1000000000011 with flow type 1050",
                "Close out our deposit in company 0001 before maturity",
            ],
        ),
    ]

    agent_card = AgentCard(
        name="treasury-transaction-agent",
        description=(
            "Expert financial department manager for SAP Treasury & Risk Management. "
            "Coordinates specialist agents — Analyzer for proposal generation and "
            "Dealer for transaction execution — to deliver cost-optimized treasury "
            "instrument recommendations and execute confirmed changes for the end user."
        ),
        url=agent_url,
        version="1.0.0",
        defaultInputModes=["text", "text/plain"],
        defaultOutputModes=["text", "text/plain"],
        capabilities=AgentCapabilities(streaming=True, pushNotifications=True),
        skills=skills,
    )
    push_config_store = InMemoryPushNotificationConfigStore()
    httpx_client = httpx.AsyncClient()
    push_sender = LoggingPushNotificationSender(
        httpx_client=httpx_client,
        config_store=push_config_store,
    )
    server = A2AStarletteApplication(
        agent_card=agent_card,
        http_handler=DefaultRequestHandler(
            agent_executor=AgentExecutor(),
            task_store=InMemoryTaskStore(),
            push_config_store=push_config_store,
            push_sender=push_sender,
        ),
    )

    @asynccontextmanager
    async def lifespan(_app: object) -> AsyncIterator[None]:
        from app.core.metering import validate_metering_env

        try:
            validate_metering_env()
        except RuntimeError as exc:
            logger.critical("[METERING] Startup aborted: %s", exc)
            raise
        try:
            yield
        finally:
            await httpx_client.aclose()

    app = server.build(lifespan=lifespan)
    if _IAS_MIDDLEWARE_AVAILABLE and StarletteIASTelemetryMiddleware is not None:
        StarletteIASTelemetryMiddleware(app=app).register()
        logger.info("IAS telemetry middleware registered")
    app.add_middleware(A2ARawBodyLoggerASGI)
    for route in create_ord_routes():
        app.routes.append(route)
    app.routes.append(Route("/agent-card", load_and_enrich_agent_card, methods=["GET"]))
    app.routes.append(Route("/health", health_check, methods=["GET"]))
    app.routes.append(Route("/ready", readiness_check, methods=["GET"]))
    app.routes.append(Route("/observer/events", observer_events, methods=["GET"]))
    logger.info("Health endpoints registered: /health, /ready")
    logger.info("ORD endpoints registered: /.well-known/open-resource-discovery")
    logger.info("Agent Card endpoint registered: /agent-card")
    logger.info("Observer SSE endpoint registered: /observer/events")
    return app


if __name__ == "__main__":
    main()
