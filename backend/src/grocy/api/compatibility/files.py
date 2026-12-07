from collections.abc import AsyncIterator
from html import escape

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import HTMLResponse, StreamingResponse
from starlette.concurrency import run_in_threadpool

from grocy.api.auth import AuthenticatedActor, LegacyActor
from grocy.api.downloads import downloadable
from grocy.api.locale import request_locale
from grocy.api.session import DbSession
from grocy.compatibility.lessql import query_parameters
from grocy.compatibility.php import php_error
from grocy.core.cache_control import LONG_CACHE
from grocy.core.errors import GrocyError
from grocy.core.request_context import legacy_page
from grocy.core.urls import construct_url, request_base
from grocy.domains.files import storage
from grocy.domains.files.mime import content_type
from grocy.domains.files.storage import GROCY_FILES
from grocy.domains.system.localization import translator

router = APIRouter(tags=["files"])


def _file_query(request: Request) -> dict[str, str]:
    """File options use PHP query registration and ignore array-valued options."""
    return {
        key: value
        for key, value in query_parameters(request.scope.get("query_string", b"")).items()
        if isinstance(key, str) and isinstance(value, str)
    }


async def _grocy_file(request: Request, group: str, file_name: str, *, named: bool) -> Response:
    """FilesApiController::ShowFile: libmagic type, inline name, 404 for a caught failure."""
    query = _file_query(request)
    try:
        stored = await storage.read(
            GROCY_FILES,
            group,
            file_name,
            width=query.get("best_fit_width"),
            height=query.get("best_fit_height"),
            picture=query.get("force_serve_as") == "picture",
            named=named,
        )
        mime = await run_in_threadpool(content_type, stored.path)
    except GrocyError as error:
        if error.status_code >= 500:
            raise
        raise php_error(error.message, status_code=404) from error
    head = request.method == "HEAD"

    async def chunks() -> AsyncIterator[bytes]:
        if head:
            return
        with stored.path.open("rb") as stream:
            while chunk := await run_in_threadpool(stream.read, 1048576):
                yield chunk

    response = StreamingResponse(
        chunks(), headers={"Content-Type": mime, "Cache-Control": LONG_CACHE}
    )
    response.raw_headers.append(
        (b"content-disposition", f'inline; filename="{stored.name}"'.encode())
    )
    return response


@router.get("/api/files/{group}/{file_name}", dependencies=[downloadable(link_permission="")])
@router.head("/api/files/{group}/{file_name}", include_in_schema=False)
@router.put("/api/files/{group}/{file_name}")
@router.delete("/api/files/{group}/{file_name}")
async def file_request(
    group: str, file_name: str, request: Request, _actor: LegacyActor, session: DbSession
) -> Response:
    await session.rollback()
    if request.method == "PUT":
        await storage.write(GROCY_FILES, group, file_name, request.stream())
        return Response(status_code=204)
    if request.method == "DELETE":
        await storage.remove(GROCY_FILES, group, file_name)
        return Response(status_code=204)
    return await _grocy_file(request, group, file_name, named=False)


@router.api_route(
    "/files/{group}/{file_name}",
    methods=["GET", "HEAD"],
    dependencies=[Depends(legacy_page)],
    include_in_schema=False,
)
async def show_file(
    group: str, file_name: str, request: Request, actor: AuthenticatedActor, session: DbSession
) -> Response:
    await session.rollback()
    try:
        return await _grocy_file(request, group, file_name, named=True)
    except GrocyError as error:
        if error.status_code != 404:
            raise
        locale = await request_locale(request, session, actor.user_id)
        translate = translator(locale)

        title = escape(translate("Page not found"))
        message = escape(translate("This page does not exist"))
        redirect = escape(
            translate("You will be redirected to the default page in %s seconds") % "5"
        )
        home = escape(construct_url(request_base(request), "/"), quote=True)
        return HTMLResponse(
            f'<!DOCTYPE html><html lang="{escape(locale, quote=True)}"><head>'
            f'<title>{title}</title><meta http-equiv="refresh" content="5;url={home}">'
            f"</head><body><h1>{message}</h1><p>{redirect}</p></body></html>",
            status_code=404,
        )
