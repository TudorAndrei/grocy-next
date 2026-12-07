"""Values that one request carries from middleware to dependencies and handlers."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from typing import TYPE_CHECKING

from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import HTTPConnection
from starlette.types import Scope

if TYPE_CHECKING:
    # The error handler reads this module, and actor.py raises GrocyError.
    from grocy.core.actor import Actor

_API_PATH = "grocy_api_path"
_LEGACY_PAGE = "grocy_legacy_base_path"
_SESSION = "grocy_session"
_ACTOR = "grocy_actor"


def api_path(request: HTTPConnection) -> str:
    """The path inside the application, after the configured mount is removed."""
    return request.scope.get(_API_PATH, request.url.path)


def set_api_path(scope: Scope, path: str) -> None:
    scope[_API_PATH] = path


def mark_legacy_page(scope: Scope, legacy: bool = True) -> None:
    """Answer errors like a Grocy page: a login redirect or an HTML error page."""
    scope[_LEGACY_PAGE] = legacy


async def legacy_page(request: HTTPConnection) -> None:
    """A route dependency for the Grocy pages that the legacy API serves."""
    mark_legacy_page(request.scope)


def is_legacy_page(request: HTTPConnection) -> bool:
    return bool(request.scope.get(_LEGACY_PAGE))


def header_values(request: HTTPConnection, name: str) -> list[bytes]:
    """Every raw value of one header, in the order the client sent them."""
    wanted = name.lower().encode()
    return [value for key, value in request.scope["headers"] if key.lower() == wanted]


def joined_header(request: HTTPConnection, name: str) -> bytes:
    """One header as PHP's $_SERVER sees it: values trimmed and joined with commas."""
    return b", ".join(value.strip(b" \t") for value in header_values(request, name))


def cookie_header(request: HTTPConnection) -> bytes:
    return b"; ".join(header_values(request, "cookie"))


def bind_session(request: HTTPConnection, session: AsyncSession) -> None:
    setattr(request.state, _SESSION, session)


def bound_session(request: HTTPConnection) -> AsyncSession | None:
    return getattr(request.state, _SESSION, None)


def current_actor(request: HTTPConnection) -> Actor | None:
    return getattr(request.state, _ACTOR, None)


def set_actor(request: HTTPConnection, actor: Actor) -> None:
    setattr(request.state, _ACTOR, actor)


@contextmanager
def bound(request: HTTPConnection, session: AsyncSession, actor: Actor) -> Generator[None]:
    """Let the route dependencies reuse an authenticated session and actor."""
    bind_session(request, session)
    set_actor(request, actor)
    try:
        yield
    finally:
        delattr(request.state, _ACTOR)
        delattr(request.state, _SESSION)
