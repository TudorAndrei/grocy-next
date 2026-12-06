"""Request values that a database session carries in its info dictionary."""

from collections.abc import Mapping
from typing import Any, Protocol

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

DEFAULT_ACTOR_USER_ID = 1

_ACTOR_USER_ID = "actor_user_id"
_NATIVE_USER_DEFAULTS = "native_user_defaults"
_WRITE_LOCK = "write_lock"


class _HasInfo(Protocol):
    @property
    def info(self) -> dict[Any, Any]: ...


def actor_user_id(session: _HasInfo) -> int:
    return session.info.get(_ACTOR_USER_ID, DEFAULT_ACTOR_USER_ID)


def set_actor_user_id(session: _HasInfo, user_id: int) -> None:
    session.info[_ACTOR_USER_ID] = user_id


def native_user_defaults(session: _HasInfo) -> Mapping[str, Any]:
    """User settings that the native runtime resolved for this request."""
    return session.info.get(_NATIVE_USER_DEFAULTS, {})


def set_native_user_defaults(session: _HasInfo, values: Mapping[str, Any]) -> None:
    session.info[_NATIVE_USER_DEFAULTS] = values


async def begin_write(session: AsyncSession) -> None:
    """Take the SQLite write lock at the start of the transaction, once per session."""
    if session.info.get(_WRITE_LOCK):
        return
    await session.execute(text("BEGIN IMMEDIATE"))
    session.info[_WRITE_LOCK] = True
