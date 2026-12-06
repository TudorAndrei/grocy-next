from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from grocy.api.legacy_http import application_scope
from grocy.core.routing import API_ROOT, is_next_api

_GROCY_CORS = (
    (b"access-control-allow-origin", b"*"),
    (b"access-control-allow-headers", b"*"),
    (b"access-control-allow-methods", b"GET, POST, PUT, DELETE, OPTIONS"),
)


class GrocyCorsHeadersMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = application_scope(scope).get("path", "")
        api = path.startswith(API_ROOT)
        named_file = path.startswith("/files/")
        native_auth = path in {"/login", "/logout"}
        if scope["type"] != "http" or not (api or named_file or native_auth):
            await self.app(scope, receive, send)
            return

        async def send_with_cors(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                if not is_next_api(path):
                    headers = [
                        (name, value)
                        for name, value in headers
                        if not name.lower().startswith(b"access-control-")
                    ]
                present = {name.lower() for name, _ in headers}
                defaults = _GROCY_CORS
                if is_next_api(path):
                    defaults += ((b"cache-control", b"no-store"),)
                for name, value in defaults:
                    if name not in present:
                        headers.append((name, value))
                message = {**message, "headers": headers}
            await send(message)

        if (named_file or native_auth) and scope["method"] == "OPTIONS":
            response = Response(headers={"Content-Type": "text/html; charset=UTF-8"})
            await response(scope, receive, send_with_cors)
            return
        await self.app(scope, receive, send_with_cors)
