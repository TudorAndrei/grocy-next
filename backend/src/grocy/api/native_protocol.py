"""Relay compatibility requests through PHP's HTTP request context."""

from fastapi import Request
from starlette.types import ASGIApp, Receive, Scope, Send

from grocy.api.auth import authenticate_request
from grocy.compatibility.generic import NativeStatements
from grocy.compatibility.http_request import NativeHttpRuntime, NativeHttpTerminal
from grocy.compatibility.native_runtime import (
    bind_native_request,
    native_action,
    native_configuration,
    native_response,
    native_uri,
)
from grocy.compatibility.values import decode_value
from grocy.core.config import get_settings
from grocy.core.errors import GrocyError, grocy_error_handler
from grocy.core.request_context import bind_session, set_api_path
from grocy.core.routing import API_PREFIX, V2_ROOT, is_next_api
from grocy.db.session import get_session_factory
from grocy.db.session_info import set_native_user_defaults
from grocy.domains.nutrition.cleanup import delete_product_nutrition


class NativeProtocol:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        # PHP resolves its own base path, so a mounted legacy path is only known to contain /api/.
        # Grocy has no /api/v2 route, so the v2 root stays with the application.
        if (
            scope["type"] != "http"
            or API_PREFIX not in path
            or is_next_api(path)
            or path == V2_ROOT
        ):
            await self.app(scope, receive, send)
            return
        runtime: NativeHttpRuntime = scope["app"].state.native_http.request(scope, receive, send)
        request = Request(scope, receive)
        settings = get_settings()
        async with get_session_factory()() as session:
            statements = NativeStatements(
                session, before_delete={"products": delete_product_nutrition}
            )
            try:
                result = await runtime.request_context(
                    method=scope["method"],
                    uri=native_uri(request),
                    headers=scope["headers"],
                    configuration=native_configuration(session),
                    default_permissions=settings.default_permissions,
                    api_key_header=settings.api_key_header,
                    execute=statements.execute,
                )
                if result.get("terminal"):
                    await runtime.finish()
                    return
                context = result["context"]
                bind_native_request(request, runtime, context)
                bind_session(request, session)
                set_native_user_defaults(
                    session, {"stock_due_soon_days": decode_value(context["stock_due_soon_days"])}
                )
                if context["base_path"] and path.startswith(context["base_path"]):
                    set_api_path(scope, path[len(context["base_path"]) :])
                if not result["matched"]:
                    response = native_response(result)
                    await runtime.emit(
                        response.status_code, response.raw_headers, bytes(response.body)
                    )
                else:
                    try:
                        actor = await authenticate_request(request, session)
                    except GrocyError as error:
                        response = await grocy_error_handler(request, error)
                        headers = (
                            [
                                (name, value)
                                for name, value in response.raw_headers
                                if name not in {b"content-length", b"content-type"}
                            ]
                            if response.status_code == 401
                            else response.raw_headers
                        )
                        headers.extend(
                            (name.lower().encode(), ", ".join(values).encode())
                            for name, values in result["headers"].items()
                            if name.lower().startswith("access-control-")
                        )
                        status = response.status_code
                        body = bytes(response.body)
                        if status == 401:
                            body = b""
                            if not context["is_api_route"]:
                                status = 302
                                headers.append((b"location", context["login_url"].encode()))
                        await runtime.emit(status, headers, body)
                    else:
                        await native_action(
                            request,
                            session,
                            "http_dispatch",
                            "",
                            actor.user_id,
                            body=b"",
                            execute=statements.execute,
                        )
                await runtime.finish()
            except NativeHttpTerminal:
                await runtime.finish()
            except GrocyError as error:
                if runtime.sent:
                    raise
                response = await grocy_error_handler(request, error)
                await response(scope, receive, send)
            finally:
                await runtime.close()
