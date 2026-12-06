from typing import Annotated

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import FileResponse

from grocy.api.auth import CurrentActor
from grocy.core.cache_control import LONG_CACHE
from grocy.domains.files import storage
from grocy.domains.files.storage import APP_FILES

router = APIRouter(tags=["files"])


@router.get("/files/{group}/{file_name:path}")
async def get_file(
    group: str,
    file_name: str,
    _actor: CurrentActor,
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
async def put_file(group: str, file_name: str, request: Request, _actor: CurrentActor) -> Response:
    await storage.write(APP_FILES, group, file_name, request.stream())
    return Response(status_code=204)


@router.delete("/files/{group}/{file_name:path}", status_code=204)
async def delete_file(group: str, file_name: str, _actor: CurrentActor) -> Response:
    await storage.remove(APP_FILES, group, file_name)
    return Response(status_code=204)
