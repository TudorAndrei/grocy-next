"""Find the actor of an API request, with the credential rules of its API family."""

import os
from typing import Annotated, Any

from fastapi import Depends, Header, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import NoResultFound

from grocy.api.downloads import is_downloadable
from grocy.api.permissions import require_request_permission
from grocy.api.session import get_db_session
from grocy.compatibility.auth import select_key, select_session
from grocy.compatibility.lessql import cookie_parameters, query_parameters
from grocy.compatibility.native_runtime import authenticate_native_request
from grocy.compatibility.php import php_error
from grocy.core import download_links
from grocy.core.actor import Actor
from grocy.core.auth import MissingKeyUser, actor_for_user, key_actor
from grocy.core.config import OPEN_MODES, Settings, get_settings
from grocy.core.errors import UnauthorizedError
from grocy.core.php_values import truthy
from grocy.core.request_context import (
    api_path,
    cookie_header,
    current_actor,
    header_values,
    joined_header,
)
from grocy.core.routing import is_calendar_feed, is_next_api
from grocy.db.models.users import User
from grocy.domains.users.credentials import SESSION_COOKIE
from grocy.domains.users.service import UsersService

# OpenAPI names the default key header. Requests are read with the configured name.
DocumentedKeyHeader = Annotated[
    str | None, Header(alias=Settings.model_fields["api_key_header"].default)
]


async def authenticate_request(
    request: Request, session: AsyncSession, key: str | None = None
) -> Actor:
    """The request's actor. `key` is a key that the caller already read from the request."""
    if actor := current_actor(request):
        return actor
    if actor := await _download_token_actor(request, session):
        return actor
    settings = get_settings()
    if not is_next_api(request.url.path):
        if settings.use_native_php:
            return await authenticate_native_request(request, session)
        return await _release_request_actor(request, session)
    key = key or request.headers.get(settings.api_key_header)
    query_key = request.query_params.get(settings.api_key_header)
    candidates = [
        (key, "default"),
        (key, "grocy-next"),
        (query_key, "default"),
        (query_key, "grocy-next"),
    ]
    for candidate, key_type in candidates:
        if candidate and (actor := await key_actor(session, candidate, key_type)):
            return actor
    if not settings.use_native_php:
        return await _release_request_actor(request, session)
    raise UnauthorizedError("Invalid API key" if key or query_key else "Missing API key")


async def _download_token_actor(request: Request, session: AsyncSession) -> Actor | None:
    """Accept a signed download link for the exact GET it was issued for, else defer."""
    if request.method != "GET":
        return None
    token, rest = download_links.strip_token(
        request.scope.get("query_string", b"").decode("latin-1")
    )
    if token is None:
        return None
    path = api_path(request)
    path_and_query = f"{path}?{rest}" if rest else path
    if not is_downloadable(request.app, path_and_query):
        return None
    user_id = download_links.verify(token, path_and_query)
    if user_id is None:
        return None
    try:
        return await actor_for_user(session, user_id)
    except NoResultFound:
        return None


async def _release_request_actor(request: Request, session: AsyncSession) -> Actor:
    """Grocy's authentication middleware for the configured AUTH_CLASS, in Python."""
    settings = get_settings()
    if settings.mode in OPEN_MODES or truthy(settings.disable_auth):
        user_id = await session.scalar(select(User.id).order_by(User.id).limit(1))
        if user_id is None:
            raise UnauthorizedError("No default user exists")
        return await actor_for_user(session, user_id)
    if settings.auth_mode != "session":
        try:
            return await _release_key_actor(request, session)
        except UnauthorizedError:
            if settings.auth_mode == "api-key":
                raise
    if settings.auth_mode == "reverse-proxy":
        return await _proxy_user_actor(request, session)
    selected, user_id = await select_session(
        session, cookie_parameters(cookie_header(request)).get(SESSION_COOKIE)
    )
    if selected and user_id is not None:
        return await actor_for_user(session, user_id)
    raise UnauthorizedError("Invalid API key")


async def _proxy_user_actor(request: Request, session: AsyncSession) -> Actor:
    settings = get_settings()
    name = settings.reverse_proxy_auth_header
    if settings.reverse_proxy_auth_use_env and not name.startswith("HTTP_"):
        username = os.environ.get(name)
        if username is None:
            raise php_error(
                f"ReverseProxyAuthMiddleware: {name} env variable is missing "
                "(could not be found in $_SERVER array)"
            )
        if not username:
            raise php_error(f"ReverseProxyAuthMiddleware: {name} env variable is invalid")
    else:
        values = header_values(request, name.removeprefix("HTTP_").replace("_", "-"))
        if not values:
            if settings.reverse_proxy_auth_use_env:
                raise php_error(
                    f"ReverseProxyAuthMiddleware: {name} env variable is missing "
                    "(could not be found in $_SERVER array)"
                )
            raise php_error(f"ReverseProxyAuthMiddleware: {name} header is missing or invalid")
        username = b", ".join(values).decode("utf-8", "surrogateescape")
        if settings.reverse_proxy_auth_use_env and not username:
            raise php_error(f"ReverseProxyAuthMiddleware: {name} env variable is invalid")
    user_id = await session.scalar(select(User.id).where(User.username == username).limit(1))
    if user_id is None:
        await UsersService(session).create_user(
            {"username": username, "first_name": "", "last_name": "", "password": ""}
        )
        user_id = await session.scalar(select(User.id).where(User.username == username).limit(1))
    if user_id is None:
        raise UnauthorizedError("Invalid proxy user")
    return await actor_for_user(session, user_id)


async def _release_key_actor(request: Request, session: AsyncSession) -> Actor:
    settings = get_settings()
    parameters = query_parameters(request.scope.get("query_string", b""))
    candidates = [
        (joined_header(request, settings.api_key_header), "default"),
        (parameters.get(settings.api_key_header), "default"),
    ]
    if is_calendar_feed(request.url.path):
        candidates.append((parameters.get("secret"), "special-purpose-calendar-ical"))
    for candidate, kind in candidates:
        selected, user_id = await select_key(session, candidate, kind)
        if selected:
            if user_id is None:
                raise MissingKeyUser("Invalid API key")
            return await actor_for_user(session, user_id)
        extension_type = "calendar" if kind == "special-purpose-calendar-ical" else "grocy-next"
        if (key := _extension_key(candidate)) and (
            actor := await key_actor(session, key, extension_type)
        ):
            return actor
    raise UnauthorizedError("Invalid API key")


def _extension_key(candidate: Any) -> str | None:
    """Extension keys keep their own expiry and scope rules.

    A raw header is read as UTF-8 only, so a byte key cannot select a different key.
    """
    if isinstance(candidate, bytes):
        try:
            candidate = candidate.decode()
        except UnicodeDecodeError:
            return None
    if not isinstance(candidate, str) or not truthy(candidate):
        return None
    try:
        candidate.encode()
    except UnicodeEncodeError:
        return None
    return candidate


async def require_api_key(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    _documented_key: DocumentedKeyHeader = None,
) -> Actor:
    actor = await authenticate_request(request, session)
    require_request_permission(request, actor)
    return actor


async def authenticated_api_key(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    _documented_key: DocumentedKeyHeader = None,
) -> Actor:
    # Native controllers check permissions at their original exception boundary.
    return await authenticate_request(request, session)


CurrentActor = Annotated[Actor, Depends(require_api_key)]
AuthenticatedActor = Annotated[Actor, Depends(authenticated_api_key)]
