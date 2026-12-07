from fastapi import APIRouter, Request, Response

from grocy.api.auth import AuthenticatedActor
from grocy.api.downloads import downloadable
from grocy.api.locale import request_locale
from grocy.api.session import DbSession
from grocy.compatibility.input import database_errors
from grocy.compatibility.php import PhpJSONResponse
from grocy.core.urls import request_base
from grocy.domains.calendar.service import CalendarService

router = APIRouter(tags=["calendar"])


@router.get("/api/calendar/ical", dependencies=[downloadable(link_permission="")])
async def calendar_ical(
    request: Request, actor: AuthenticatedActor, session: DbSession
) -> Response:
    calendar = CalendarService(session)
    locale = await request_locale(request, session, actor.user_id)
    async with database_errors():
        document = await calendar.ical(locale, request_base(request))
    return Response(
        document,
        media_type="text/calendar",
        headers={"Content-Disposition": 'attachment; filename="Grocy.ics"'},
    )


@router.get("/api/calendar/ical/sharing-link")
async def calendar_sharing_link(
    request: Request, actor: AuthenticatedActor, session: DbSession
) -> Response:
    calendar = CalendarService(session)
    async with database_errors():
        url = await calendar.sharing_link(actor.user_id, request_base(request))
    return PhpJSONResponse({"url": url})
