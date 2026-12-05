"""Run Grocy's PHP controllers for one request and relay their responses."""

import base64
import json
from pathlib import Path
from typing import Any
from urllib.parse import quote_from_bytes

from fastapi import Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from grocy.compatibility.generic import NativeStatements
from grocy.compatibility.purifier import InputPurifier, StatementExecutor
from grocy.core.actor import Actor
from grocy.core.auth import MissingKeyUser, actor_for_user, key_actor
from grocy.core.config import OPEN_MODES, get_settings
from grocy.core.errors import GrocyError, UnauthorizedError
from grocy.core.php_values import truthy
from grocy.core.request_context import joined_header
from grocy.core.routing import is_calendar_feed


def bind_native_request(request: Request, worker: InputPurifier, context: dict[str, Any]) -> None:
    """Keep the PHP worker that owns this HTTP request and the context it resolved."""
    request.state.native_runtime = worker
    request.state.native_context = context


def native_worker(request: Request) -> InputPurifier | None:
    """The request's own PHP worker, else the shared input purifier. None in Python mode."""
    return getattr(request.state, "native_runtime", None) or getattr(
        request.app.state, "input_purifier", None
    )


def native_context(request: Request) -> dict[str, Any]:
    return getattr(request.state, "native_context", {})


def native_response(result: dict[str, Any]) -> Response:
    response = Response(
        content=base64.b64decode(result["response"]),
        status_code=result["status"],
    )
    headers = {
        name.lower().encode(): ", ".join(values).encode()
        for name, values in result["headers"].items()
    }
    response.raw_headers = [
        *((name, value) for name, value in response.raw_headers if name not in headers),
        *headers.items(),
    ]
    return response


def native_uri(request: Request) -> str:
    raw = request.scope.get("raw_path")
    if raw is None:
        return str(request.url)
    path = quote_from_bytes(raw, safe="/%:@!$&'()*+,;=-._~")
    return str(request.url.replace(path=path))


def native_configuration(session: AsyncSession) -> dict[str, Any]:
    settings = get_settings()
    configuration: dict[str, Any] = {
        "GROCY_" + name: value for name, value in settings.feature_flags().items()
    }
    configuration.update(
        GROCY_BASE_URL=settings.base_url,
        GROCY_DISABLE_URL_REWRITING=settings.disable_url_rewriting,
        GROCY_DEFAULT_LOCALE=settings.default_locale,
        GROCY_DISABLE_AUTH=False,
        GROCY_MODE=settings.mode,
        GROCY_CURRENCY=settings.currency,
        GROCY_STOCK_BARCODE_LOOKUP_PLUGIN=settings.stock_barcode_lookup_plugin,
        NATIVE_FILES_ROOT=str(settings.active_files_root()),
        GROCY_LABEL_PRINTER_WEBHOOK=settings.label_printer_webhook,
        GROCY_LABEL_PRINTER_RUN_SERVER=settings.label_printer_run_server,
        GROCY_LABEL_PRINTER_HOOK_JSON=settings.label_printer_hook_json,
        GROCY_LABEL_PRINTER_PARAMS=settings.label_printer_params,
    )
    configuration.update(
        {"GROCY_" + name: value for name, value in settings.thermal_printer_configuration().items()}
    )
    filename = session.get_bind().engine.url.database
    configuration["NATIVE_DATABASE_FILE"] = (
        str(Path(filename).resolve()) if filename and filename != ":memory:" else None
    )
    return configuration


async def native_action(
    request: Request,
    session: AsyncSession,
    route: str,
    object_id: str,
    user_id: int,
    *,
    arguments: dict[str, str] | None = None,
    body: bytes | None = None,
    execute: StatementExecutor | None = None,
) -> dict[str, Any]:
    worker = native_worker(request)
    if worker is None:
        raise RuntimeError("The native PHP runtime is not running")
    settings = get_settings()
    return await worker.native_action(
        route=route,
        object_id=object_id,
        user_id=user_id,
        method=request.method,
        body=await request.body() if body is None else body,
        content_type=request.headers.get("content-type"),
        query_string=request.scope["query_string"],
        uri=native_uri(request),
        headers=request.scope["headers"],
        default_permissions=settings.default_permissions,
        datapath=settings.datapath.resolve(),
        configuration=native_configuration(session),
        arguments=arguments,
        execute=execute or NativeStatements(session).execute,
    )


async def native_action_response(
    request: Request,
    session: AsyncSession,
    route: str,
    object_id: str,
    user_id: int,
    *,
    arguments: dict[str, str] | None = None,
    body: bytes | None = None,
) -> Response:
    return native_response(
        await native_action(
            request, session, route, object_id, user_id, arguments=arguments, body=body
        )
    )


async def authenticate_native_request(request: Request, session: AsyncSession) -> Actor:
    """Authenticate with Grocy's own PHP middleware, after the extension key types."""
    settings = get_settings()
    try:
        header = joined_header(request, settings.api_key_header).decode()
    except UnicodeDecodeError:
        header = ""
    context = native_context(request)
    bypass = context.get("mode", "production") in OPEN_MODES or context.get("disable_auth", False)
    if not bypass and truthy(header) and (actor := await key_actor(session, header, "grocy-next")):
        return actor
    response = await native_action_response(
        request,
        session,
        "authenticate",
        "",
        1,
        arguments={"header": settings.api_key_header},
        body=b"",
    )
    body = json.loads(bytes(response.body))
    if response.status_code != 200:
        raise GrocyError(
            body["error_message"],
            status_code=response.status_code,
            code=None,
            details=body.get("error_details"),
        )
    if body["selected"]:
        if body["user_id"] is None:
            raise MissingKeyUser("Invalid API key")
        if context.get("direct_database"):
            return Actor(
                user_id=body["user_id"],
                username="",
                is_admin=False,
            )
        return await actor_for_user(session, body["user_id"], allow_missing=bypass)
    # Application keys retain their extension expiry rules and calendar scope.
    for key, key_type in [
        (body["header"], "grocy-next"),
        (body["query_key"], "grocy-next"),
        (body["secret"] if is_calendar_feed(request.url.path) else None, "calendar"),
    ]:
        if not isinstance(key, str):
            continue
        try:
            key = base64.b64decode(key).decode()
        except UnicodeDecodeError:
            continue
        if truthy(key) and (actor := await key_actor(session, key, key_type)):
            return actor
    raise UnauthorizedError("Invalid API key")
