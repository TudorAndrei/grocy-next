"""Stored files of the web application and short-lived download links."""

from typing import Annotated

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from grocy.api.auth import AuthenticatedActor, allowed
from grocy.api.downloads import link_permission
from grocy.core import download_links
from grocy.core.actor import Actor
from grocy.core.cache_control import LONG_CACHE
from grocy.core.errors import GrocyError
from grocy.domains.files import storage
from grocy.domains.files.storage import APP_FILES

router = APIRouter(tags=["files"])


class DownloadLinkRequest(BaseModel):
    path: str = Field(max_length=512)


class DownloadLink(BaseModel):
    url: str
    expires_at: int


@router.get("/files/{group}/{file_name:path}")
async def get_file(
    group: str,
    file_name: str,
    _actor: AuthenticatedActor,
    best_fit_width: Annotated[int | None, Query(gt=0, le=4096)] = None,
    best_fit_height: Annotated[int | None, Query(gt=0, le=4096)] = None,
    force_serve_as: str | None = None,
) -> Response:
    stored = await storage.read(
        APP_FILES,
        group,
        file_name,
        width=best_fit_width,
        height=best_fit_height,
        picture=force_serve_as == "picture",
    )
    return FileResponse(
        stored.path,
        filename=stored.name,
        media_type=stored.media_type,
        content_disposition_type="inline",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": LONG_CACHE},
    )


@router.put("/files/{group}/{file_name:path}", status_code=204)
async def put_file(
    group: str, file_name: str, request: Request, _actor: AuthenticatedActor
) -> Response:
    await storage.write(APP_FILES, group, file_name, request.stream())
    return Response(status_code=204)


@router.delete("/files/{group}/{file_name:path}", status_code=204)
async def delete_file(group: str, file_name: str, _actor: AuthenticatedActor) -> Response:
    await storage.remove(APP_FILES, group, file_name)
    return Response(status_code=204)


@router.post("/download-links")
async def create_download_link(
    body: DownloadLinkRequest,
    request: Request,
    actor: Annotated[Actor, allowed("MASTER_DATA_EDIT")],
) -> DownloadLink:
    """Return a path with a token that works for GET of exactly that path for 60 seconds."""
    permission = link_permission(request.app, body.path)
    if permission is None:
        raise GrocyError("This path cannot be downloaded with a link", status_code=400)
    actor.require(permission)
    token, expires = download_links.issue(actor.user_id, body.path)
    separator = "&" if "?" in body.path else "?"
    return DownloadLink(
        url=f"{body.path}{separator}{download_links.TOKEN_PARAMETER}={token}", expires_at=expires
    )
