"""HTTP app for the container mode: bearer check, host/origin check, /ok."""

import hmac

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

MCP_PATH = "/mcp"


class BearerMiddleware:
    """Pure ASGI middleware: everything under /mcp needs the connection key."""

    def __init__(self, app: ASGIApp, key: str) -> None:
        self.app = app
        self._expected = f"Bearer {key}".encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and (
            scope["path"] == MCP_PATH or scope["path"].startswith(MCP_PATH + "/")
        ):
            given = dict(scope["headers"]).get(b"authorization", b"")
            if not hmac.compare_digest(given, self._expected):
                response = JSONResponse({"error": "unauthorized"}, status_code=401)
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


async def _ok(request: Request) -> PlainTextResponse:
    return PlainTextResponse("web-vault ok")


def build_app(server: MCPServer, key: str, port: int) -> Starlette:
    app = server.streamable_http_app(
        streamable_http_path=MCP_PATH,
        host="127.0.0.1",
        transport_security=TransportSecuritySettings(
            allowed_hosts=[f"127.0.0.1:{port}", f"localhost:{port}"],
            allowed_origins=[f"http://127.0.0.1:{port}", f"http://localhost:{port}"],
        ),
    )
    # Added to the SDK app itself so its lifespan (session manager) keeps running.
    app.router.routes.insert(0, Route("/ok", _ok, methods=["GET"]))
    app.add_middleware(BearerMiddleware, key=key)
    return app
