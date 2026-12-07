"""Run Grocy's PHP controllers for one request and relay their responses."""

import base64
from typing import Any
from urllib.parse import quote_from_bytes

from fastapi import FastAPI, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from grocy.compatibility.generic import NativeStatements
from grocy.compatibility.http_request import NativeHttpRequests
from grocy.compatibility.php_worker import NativeWorker, StatementExecutor
from grocy.compatibility.purifier import PhpActionWorker
from grocy.core.config import get_settings

_HTTP = "grocy_native_http"
_WORKER = "grocy_native_worker"
_CONTEXT = "grocy_native_context"


def set_native_http(app: FastAPI, http: NativeHttpRequests | None) -> None:
    """Keep the shared PHP HTTP runtime of native mode, or None in Python mode."""
    setattr(app.state, _HTTP, http)


def native_http(app: FastAPI) -> NativeHttpRequests:
    http = getattr(app.state, _HTTP, None)
    if http is None:
        raise RuntimeError("The native PHP HTTP runtime is not running")
    return http


def bind_native_request(request: Request, worker: NativeWorker, context: dict[str, Any]) -> None:
    """Keep the PHP worker that owns this HTTP request and the context it resolved."""
    setattr(request.state, _WORKER, worker)
    setattr(request.state, _CONTEXT, context)


def native_worker(request: Request) -> NativeWorker | None:
    """The request's own PHP worker, else a new action worker. None in Python mode."""
    worker = getattr(request.state, _WORKER, None)
    if worker is not None:
        return worker
    settings = get_settings()
    return PhpActionWorker(settings.php_executable) if settings.use_native_php else None


def native_context(request: Request) -> dict[str, Any]:
    return getattr(request.state, _CONTEXT, {})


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
    database = settings.database_file()
    configuration["NATIVE_DATABASE_FILE"] = str(database.resolve()) if database else None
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
