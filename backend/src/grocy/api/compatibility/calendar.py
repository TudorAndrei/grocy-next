from fastapi import APIRouter, Request, Response
from sqlalchemy.exc import DBAPIError

from grocy.api.auth import AuthenticatedActor
from grocy.api.locale import request_locale
from grocy.compatibility.input import database_error
from grocy.compatibility.php import PhpJSONResponse
from grocy.core.auth import DbSession
from grocy.core.errors import GrocyError
from grocy.core.urls import request_base
from grocy.domains.calendar.service import CalendarService

router = APIRouter(tags=["calendar"])


@router.get("/api/calendar/ical")
async def calendar_ical(
    request: Request, actor: AuthenticatedActor, session: DbSession
) -> Response:
    calendar = CalendarService(session)
    locale = await request_locale(request, session, actor.user_id)
    try:
        document = await calendar.ical(locale, request_base(request))
    except DBAPIError as error:
        raise GrocyError(database_error(error).message, code=None) from error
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
    try:
        url = await calendar.sharing_link(actor.user_id, request_base(request))
    except DBAPIError as error:
        raise GrocyError(database_error(error).message, code=None) from error
    return PhpJSONResponse({"url": url})
