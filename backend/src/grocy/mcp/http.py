"""The standard MCP streamable HTTP transport, mounted in the application."""

from __future__ import annotations

from starlette.requests import Request
from starlette.routing import Mount, Route
from starlette.types import ASGIApp, Receive, Scope, Send

from grocy.api.auth import authenticate_request
from grocy.core.config import get_settings
from grocy.core.errors import GrocyError, error_response
from grocy.core.request_context import set_actor
from grocy.db.session import get_session_factory
from grocy.mcp.server import create_mcp_server

MCP_HTTP_PATH = "/api/v2/mcp"


def _bearer_as_key(scope: Scope) -> Scope:
    """Accept an Authorization bearer token as the API key when the key header is empty."""
    name = get_settings().api_key_header.lower().encode()
    headers = scope["headers"]
    if any(key == name and value for key, value in headers):
        return scope
    scheme, _, token = Request(scope).headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return scope
    kept = [(key, value) for key, value in headers if key != name]
    return {**scope, "headers": [*kept, (name, token.strip().encode("latin-1"))]}


class McpAuthGate:
    """Reject a request without a valid API key before the MCP session starts.

    The resolved actor is kept in the request state, so a tool call in the same request
    does not authenticate again. Every HTTP request is checked, so a key that is revoked
    or a permission that changes takes effect on the next call.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            scope = _bearer_as_key(scope)
            request = Request(scope)
            try:
                async with get_session_factory()() as session:
                    set_actor(request, await authenticate_request(request, session))
            except GrocyError as error:
                response = error_response(
                    error,
                    status_code=401 if error.status_code in {401, 403} else error.status_code,
                    headers={"WWW-Authenticate": "Bearer"},
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


class _TrailingSlash:
    """Serve `/api/v2/mcp` as `/api/v2/mcp/`, since MCP clients do not follow a redirect."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        inner = dict(scope)
        inner["root_path"] = scope.get("root_path", "") + MCP_HTTP_PATH
        inner["path"] = scope["path"].rstrip("/") + "/"
        await self.app(inner, receive, send)


def create_mcp_http_app():
    """Build the streamable HTTP application. Its `lifespan` must run with the host's.

    The transport is stateless: no session id is kept between requests, so every request
    carries its own API key and resolves its own actor, and any worker can serve it.
    """
    return create_mcp_server(http=True).http_app(path="/", stateless_http=True, json_response=True)


def mcp_http_routes(mcp_app) -> list[Mount | Route]:
    gate = McpAuthGate(mcp_app)
    return [
        Route(MCP_HTTP_PATH, _TrailingSlash(gate)),
        Mount(MCP_HTTP_PATH, app=gate),
    ]
