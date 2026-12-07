"""Formatted descriptions for web views, separate from stored compatibility values."""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from grocy.api.auth import AuthenticatedActor
from grocy.api.locale import request_locale
from grocy.api.session import DbSession
from grocy.domains.catalog import descriptions
from grocy.domains.catalog.descriptions import ContentEntity

router = APIRouter(tags=["content"])


class FormattedContent(BaseModel):
    id: int
    html: str


class FormattedDescription(BaseModel):
    html: str


class EditorDraft(BaseModel):
    html: str
    paste: bool = False


@router.get("/content/{entity}")
async def formatted_descriptions(
    entity: ContentEntity, _actor: AuthenticatedActor, session: DbSession
) -> list[FormattedContent]:
    # Native page controllers render descriptions without checking mutation permissions.
    return [
        FormattedContent(id=identity, html=html)
        for identity, html in await descriptions.rendered_descriptions(session, entity)
    ]


@router.post("/content/{entity}/editor", response_class=HTMLResponse)
async def description_editor(
    entity: ContentEntity,
    body: EditorDraft,
    request: Request,
    actor: AuthenticatedActor,
    session: DbSession,
) -> HTMLResponse:
    locale = await request_locale(request, session, actor.user_id)
    return HTMLResponse(
        await descriptions.description_editor(entity, body.html, locale, paste=body.paste)
    )


@router.get("/content/{entity}/{object_id}")
async def formatted_description(
    entity: ContentEntity,
    object_id: int,
    _actor: AuthenticatedActor,
    session: DbSession,
) -> FormattedDescription:
    return FormattedDescription(
        html=await descriptions.rendered_description(session, entity, object_id)
    )
