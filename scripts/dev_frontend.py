"""Local frontend server on its own port.

The pages are rendered by the backend (Jinja), so this server does two things: it serves app/static itself
(CSS, JS, fonts, never cached, so an edit shows on reload) and passes every other request to the backend.
The browser sees one address, so cookies, forms and htmx work as they do in production. Local use only.

    uv run uvicorn app.main:app --reload --port 8001        # backend
    uv run python scripts/dev_frontend.py --port 5173 --backend http://localhost:8001
"""
import argparse
from html import escape
from pathlib import Path

import httpx
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"
METHODS = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
HOP_BY_HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailer",
              "transfer-encoding", "upgrade"}


class FreshStatic(StaticFiles):
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["cache-control"] = "no-cache"
        return response


def create_frontend(backend: str, transport: httpx.AsyncBaseTransport | None = None) -> Starlette:
    # 120 s: drafting waits for the AI. Redirects go back to the browser, not followed here.
    client = httpx.AsyncClient(base_url=backend, transport=transport, timeout=120, follow_redirects=False)

    async def forward(request: Request) -> Response:
        headers = [(k, v) for k, v in request.headers.items() if k not in HOP_BY_HOP | {"content-length"}]
        url = httpx.URL(path=request.url.path, query=request.url.query.encode())
        try:
            async with client.stream(request.method, url, headers=headers, content=await request.body()) as upstream:
                body = b"".join([chunk async for chunk in upstream.aiter_raw()])
        except httpx.TransportError:
            return HTMLResponse(f"<h1>Backend not reachable</h1><p>Start it on {escape(backend)}, then reload.</p>",
                                status_code=502)
        response = Response(body, status_code=upstream.status_code)
        # raw_headers keeps every Set-Cookie line
        response.raw_headers = [(k.lower(), v) for k, v in upstream.headers.raw
                                if k.decode().lower() not in HOP_BY_HOP]
        return response

    return Starlette(routes=[Mount("/static", FreshStatic(directory=STATIC)),
                             Route("/{path:path}", forward, methods=METHODS)])


if __name__ == "__main__":
    import uvicorn

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=5173)
    parser.add_argument("--backend", default="http://localhost:8001")
    args = parser.parse_args()
    uvicorn.run(create_frontend(args.backend), host="127.0.0.1", port=args.port)
