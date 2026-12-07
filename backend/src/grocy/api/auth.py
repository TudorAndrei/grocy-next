"""Find the actor of an API request, with the credential rules of its API family."""

import base64
import json
import os
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import NoResultFound

from grocy.api.downloads import link_permission
from grocy.api.permissions import require_request_permission
from grocy.api.session import get_db_session
from grocy.compatibility.auth import select_key, select_session
from grocy.compatibility.lessql import cookie_parameters, query_parameters
from grocy.compatibility.native_runtime import native_action_response, native_context
from grocy.compatibility.php import php_error
from grocy.core import download_links
from grocy.core.actor import Actor
from grocy.core.config import OPEN_MODES, Settings, get_settings
from grocy.core.errors import GrocyError, UnauthorizedError
from grocy.core.php_values import truthy
from grocy.core.request_context import (
    api_path,
    cookie_header,
    current_actor,
    header_values,
    joined_header,
)
from grocy.core.routing import is_calendar_feed, is_next_api
from grocy.domains.users.credentials import (
    SESSION_COOKIE,
    KeyType,
    MissingKeyUser,
    actor_for_user,
    extension_type,
    first_user_id,
    key_actor,
    key_candidates,
    user_id_by_name,
)
from grocy.domains.users.service import UsersService

# OpenAPI names the default key header. Requests are read with the configured name.
DocumentedKeyHeader = Annotated[
    str | None, Header(alias=Settings.model_fields["api_key_header"].default)
]


async def authenticate_request(request: Request, session: AsyncSession) -> Actor:
    if actor := current_actor(request):
        return actor
    if actor := await _download_token_actor(request, session):
        return actor
    settings = get_settings()
    if not is_next_api(api_path(request)):
        if settings.use_native_php:
            return await _native_request_actor(request, session)
        return await _release_request_actor(request, session)
    key = request.headers.get(settings.api_key_header)
    query_key = request.query_params.get(settings.api_key_header)
    for candidate, kind in key_candidates(key, query_key, calendar_feed=False):
        for key_type in (kind, extension_type(kind)):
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
    if link_permission(request.app, path_and_query) is None:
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
        user_id = await first_user_id(session)
        if user_id is None:
            raise UnauthorizedError("No default user exists")
        return await actor_for_user(session, user_id)
    if settings.auth_mode.accepts_api_key:
        try:
            return await _release_key_actor(request, session)
        except UnauthorizedError:
            if settings.auth_mode.needs_api_key:
                raise
    if settings.auth_mode.reads_proxy_user:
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
    user_id = await user_id_by_name(session, username)
    if user_id is None:
        await UsersService(session).create_user(
            {"username": username, "first_name": "", "last_name": "", "password": ""}
        )
        user_id = await user_id_by_name(session, username)
    if user_id is None:
        raise UnauthorizedError("Invalid proxy user")
    return await actor_for_user(session, user_id)


async def _release_key_actor(request: Request, session: AsyncSession) -> Actor:
    settings = get_settings()
    parameters = query_parameters(request.scope.get("query_string", b""))
    candidates = key_candidates(
        joined_header(request, settings.api_key_header),
        parameters.get(settings.api_key_header),
        parameters.get("secret"),
        calendar_feed=is_calendar_feed(api_path(request)),
    )
    for candidate, kind in candidates:
        selected, user_id = await select_key(session, candidate, kind)
        if selected:
            if user_id is None:
                raise MissingKeyUser("Invalid API key")
            return await actor_for_user(session, user_id)
        if (key := _extension_key(candidate)) and (
            actor := await key_actor(session, key, extension_type(kind))
        ):
            return actor
    raise UnauthorizedError("Invalid API key")


async def _native_request_actor(request: Request, session: AsyncSession) -> Actor:
    """Authenticate with Grocy's own PHP middleware, after the extension key types."""
    settings = get_settings()
    try:
        header = joined_header(request, settings.api_key_header).decode()
    except UnicodeDecodeError:
        header = ""
    context = native_context(request)
    bypass = context.get("mode", "production") in OPEN_MODES or context.get("disable_auth", False)
    if (
        not bypass
        and truthy(header)
        and (actor := await key_actor(session, header, KeyType.APPLICATION))
    ):
        return actor
    response = await native_action_response(
        request,
        session,
        "authenticate",
        "",
        1,
        arguments={"header": settings.api_key_header},
        body=b"",
    )
    body = json.loads(bytes(response.body))
    if response.status_code != 200:
        raise GrocyError(
            body["error_message"],
            status_code=response.status_code,
            code=None,
            details=body.get("error_details"),
        )
    if body["selected"]:
        if body["user_id"] is None:
            raise MissingKeyUser("Invalid API key")
        if context.get("direct_database"):
            return Actor(user_id=body["user_id"], username="", is_admin=False)
        return await actor_for_user(session, body["user_id"], allow_missing=bypass)
    # PHP sends each key that it read as base64.
    candidates = key_candidates(
        body["header"],
        body["query_key"],
        body["secret"],
        calendar_feed=is_calendar_feed(api_path(request)),
    )
    for candidate, kind in candidates:
        if not isinstance(candidate, str):
            continue
        try:
            key = base64.b64decode(candidate).decode()
        except UnicodeDecodeError:
            continue
        if truthy(key) and (actor := await key_actor(session, key, extension_type(kind))):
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


async def _legacy_actor(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    _documented_key: DocumentedKeyHeader = None,
) -> Actor:
    actor = await authenticate_request(request, session)
    require_request_permission(request, actor)
    return actor


async def _signed_in_actor(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    _documented_key: DocumentedKeyHeader = None,
) -> Actor:
    # Native controllers check permissions at their original exception boundary.
    return await authenticate_request(request, session)


@dataclass(frozen=True, slots=True)
class RoutePermission:
    """The permissions that a v2 route needs, checked in order after sign-in."""

    names: tuple[str, ...]

    async def __call__(
        self,
        request: Request,
        session: Annotated[AsyncSession, Depends(get_db_session)],
        _documented_key: DocumentedKeyHeader = None,
    ) -> Actor:
        actor = await authenticate_request(request, session)
        for name in self.names:
            actor.require(name)
        return actor


def allowed(*permissions: str) -> Any:
    """The actor of a v2 route that needs all these permissions."""
    return Depends(RoutePermission(permissions))


# A legacy /api route: the permission comes from the path table in api/permissions.py.
LegacyActor = Annotated[Actor, Depends(_legacy_actor)]
# Any signed-in actor: v2 routes without a permission, and native controllers.
AuthenticatedActor = Annotated[Actor, Depends(_signed_in_actor)]
