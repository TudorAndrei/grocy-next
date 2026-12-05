"""Short-lived links for downloads that open outside the client."""

from fastapi import APIRouter
from pydantic import BaseModel, Field
from starlette.requests import Request as StarletteRequest

from grocy.api.auth import CurrentActor
from grocy.api.permissions import request_permission
from grocy.core import download_links
from grocy.core.errors import GrocyError

router = APIRouter(tags=["downloads"])


class DownloadLinkRequest(BaseModel):
    path: str = Field(max_length=512)


class DownloadLink(BaseModel):
    url: str
    expires_at: int


@router.post("/download-links")
async def create_download_link(body: DownloadLinkRequest, actor: CurrentActor) -> DownloadLink:
    """Return a path with a token that works for GET of exactly that path for 60 seconds."""
    if not download_links.is_allowed(body.path):
        raise GrocyError("This path cannot be downloaded with a link", status_code=400)
    path = body.path.split("?", 1)[0]
    target = StarletteRequest({"type": "http", "method": "GET", "path": path, "headers": []})
    actor.require(request_permission(target, actor.user_id))
    token, expires = download_links.issue(actor.user_id, body.path)
    separator = "&" if "?" in body.path else "?"
    return DownloadLink(
        url=f"{body.path}{separator}{download_links.TOKEN_PARAMETER}={token}", expires_at=expires
    )
