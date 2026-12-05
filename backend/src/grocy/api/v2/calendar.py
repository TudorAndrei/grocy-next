"""Use the same calendar events for the web agenda and the legacy export."""

from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel

from grocy.api.auth import AuthenticatedActor
from grocy.api.v2.schemas import SqlValue
from grocy.core.auth import DbSession
from grocy.core.urls import request_base
from grocy.domains.calendar.service import CalendarService
from grocy.domains.system.service import SystemService

router = APIRouter(tags=["calendar"])


class CalendarEvent(BaseModel):
    """`allDay` is set for chores, `description` for recipes, `link` and `color` in the context."""

    title: str
    start: SqlValue
    date_format: str
    allDay: bool | None = None
    description: str | None = None
    link: str | None = None
    color: SqlValue = None


class CalendarContext(BaseModel):
    events: list[CalendarEvent]
    # Setting and configuration keys are open-ended maps of the Grocy user settings and config.
    user_settings: dict[str, Any]
    config: dict[str, Any]
    locale: str


@router.get("/calendar/events", response_model_exclude_unset=True)
async def calendar_events(
    request: Request, actor: AuthenticatedActor, session: DbSession
) -> list[CalendarEvent]:
    calendar = CalendarService(session)
    languages = ",".join(request.headers.getlist("accept-language"))
    locale = await SystemService(calendar.session).locale(actor.user_id, languages)
    events = await calendar.events(locale, str(request.base_url).rstrip("/"))
    return [CalendarEvent.model_validate(event) for event in events]


@router.get("/calendar/context", response_model_exclude_unset=True)
async def calendar_context(
    request: Request, actor: AuthenticatedActor, session: DbSession
) -> CalendarContext:
    calendar = CalendarService(session)
    languages = ",".join(request.headers.getlist("accept-language"))
    return CalendarContext.model_validate(
        await calendar.context(actor.user_id, languages, request_base(request))
    )
