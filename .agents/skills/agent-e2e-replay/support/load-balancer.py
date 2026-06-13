"""SKILL-owned load balancer (independent copy, D7).

Round-robins requests across N backend pods. No sticky sessions —
this is intentional for the agent-e2e-replay SKILL: cross-pod handoff
is exactly what we want to verify (Bug #13 prod-realism).

Sourced from test-k8s/load-balancer.py shape; this is a parallel
self-contained copy under the SKILL folder per plan §D7.
"""

from __future__ import annotations

import itertools
from typing import Sequence

import click
import httpx
import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response, StreamingResponse
from starlette.routing import Route


def create_app(backends: Sequence[str]) -> Starlette:
    client = httpx.AsyncClient(timeout=httpx.Timeout(300.0, connect=10.0))
    pod_cycle = itertools.cycle(backends)

    async def proxy(request: Request) -> Response:
        target = next(pod_cycle)
        url = f"{target}{request.url.path}"
        if request.url.query:
            url += f"?{request.url.query}"

        body = await request.body()

        context_id = ""
        if body:
            try:
                import json
                data = json.loads(body)
                context_id = (
                    data.get("params", {}).get("message", {}).get("contextId", "")
                )
            except Exception:
                pass

        pod_label = target.split(":")[-1]
        print(
            f"[LB] {request.method} {request.url.path} contextId={context_id or '-'} -> :{pod_label}",
            flush=True,
        )

        headers = dict(request.headers)
        headers.pop("host", None)

        is_stream = "/observer" in request.url.path
        if body and not is_stream:
            try:
                import json
                data = json.loads(body)
                method_name = data.get("method", "")
                if "stream" in method_name:
                    is_stream = True
            except Exception:
                pass

        if is_stream:
            req = client.build_request(
                method=request.method, url=url, headers=headers, content=body,
            )
            upstream = await client.send(req, stream=True)

            async def stream_body():
                try:
                    async for chunk in upstream.aiter_bytes():
                        yield chunk
                finally:
                    await upstream.aclose()

            resp_headers = dict(upstream.headers)
            resp_headers["X-Pod-Instance"] = pod_label

            return StreamingResponse(
                stream_body(),
                status_code=upstream.status_code,
                headers=resp_headers,
            )

        resp = await client.request(
            method=request.method, url=url, headers=headers, content=body,
        )

        response_headers = dict(resp.headers)
        response_headers["X-Pod-Instance"] = pod_label

        return Response(
            content=resp.content,
            status_code=resp.status_code,
            headers=response_headers,
        )

    app = Starlette(
        routes=[
            Route(
                "/{path:path}", proxy,
                methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"],
            ),
            Route(
                "/", proxy,
                methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"],
            ),
        ],
    )
    return app


@click.command()
@click.option("--port", default=5100, help="Port for the SKILL load balancer")
@click.option(
    "--backends", default="5101,5102", help="Comma-separated backend ports"
)
def main(port: int, backends: str) -> None:
    backend_urls = [f"http://localhost:{p.strip()}" for p in backends.split(",")]
    print(f"[LB] agent-e2e-replay LB on port {port}", flush=True)
    print(f"[LB] Backends: {backend_urls}", flush=True)
    print("[LB] Mode: round-robin (no sticky sessions)", flush=True)
    print("", flush=True)
    app = create_app(backend_urls)
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="warning")


if __name__ == "__main__":
    main()
