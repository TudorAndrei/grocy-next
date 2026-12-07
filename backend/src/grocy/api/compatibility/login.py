"""Native HTML form login and cookie-only logout; the modern key API is separate."""

import time
from email.utils import formatdate

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.exc import DBAPIError

from grocy.api.auth import AuthenticatedActor
from grocy.api.session import DbSession
from grocy.compatibility.form import post_parameters
from grocy.compatibility.input import database_error
from grocy.compatibility.lessql import cookie_parameters
from grocy.compatibility.php import php_error
from grocy.core.errors import GrocyError, grocy_error_handler
from grocy.core.request_context import cookie_header, legacy_page
from grocy.core.urls import legacy_redirect
from grocy.domains.users import native_login
from grocy.domains.users.credentials import PERMANENT_SESSION_EXPIRY, SESSION_COOKIE

router = APIRouter(tags=["authentication"], dependencies=[Depends(legacy_page)])


@router.post("/login", include_in_schema=False)
async def process_login(request: Request, session: DbSession) -> Response:
    try:
        result = await native_login.login(session, await post_parameters(request))
    except GrocyError as error:
        return await grocy_error_handler(
            request, error if error.details is not None else php_error(error.message)
        )
    except DBAPIError as error:
        await session.rollback()
        return await grocy_error_handler(request, php_error(database_error(error).message))
    if result.error is not None:
        response = await grocy_error_handler(request, result.error)
    else:
        response = legacy_redirect(request, "/" if result.key else "/login?invalid=true")
    if result.key is not None:
        expiry = formatdate(PERMANENT_SESSION_EXPIRY, usegmt=True)
        age = PERMANENT_SESSION_EXPIRY - int(time.time())
        response.headers.append(
            "Set-Cookie",
            f"{SESSION_COOKIE}={result.key}; expires={expiry}; Max-Age={age}",
        )
    return response


@router.api_route("/logout", methods=["GET", "HEAD"], include_in_schema=False)
async def process_logout(
    request: Request, _actor: AuthenticatedActor, session: DbSession
) -> Response:
    header = cookie_header(request)
    await native_login.logout(session, cookie_parameters(header).get(SESSION_COOKIE))
    return legacy_redirect(request, "/")
