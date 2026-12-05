"""Credentials shared by every API family: the database session, API keys and actors."""

from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import or_, select, text, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from grocy.core.actor import Actor
from grocy.core.config import get_settings
from grocy.core.errors import UnauthorizedError
from grocy.core.permissions import resolve_permissions
from grocy.core.time import server_timestamp, server_timezone
from grocy.db.change_signal import AUTHENTICATION_WRITE
from grocy.db.models.users import ApiKey, ImportedApiKey, User, UserPermission
from grocy.db.session import get_session_factory


class MissingKeyUser(UnauthorizedError):
    """A selected credential has no user, so no later credential can replace it."""


async def get_db_session(request: Request) -> AsyncGenerator[AsyncSession]:
    if session := getattr(request.state, "grocy_session", None):
        yield session
        return
    factory = get_session_factory()
    async with factory() as session:
        if request.method not in {
            "GET",
            "HEAD",
            "OPTIONS",
        } and get_settings().active_database_url().startswith("sqlite"):
            await session.execute(text("BEGIN IMMEDIATE"))
            session.info["write_lock"] = True
        yield session


DbSession = Annotated[AsyncSession, Depends(get_db_session)]


async def authenticate_key(
    session: AsyncSession, key: str, *, key_type: str | None = None
) -> Actor:
    if key_type == "special-purpose-calendar-ical":
        local_time = server_timestamp()
        valid = ApiKey.expires > local_time
    else:
        now = datetime.now(UTC).replace(tzinfo=None)
        valid = or_(ApiKey.expires.is_(None), ApiKey.expires >= now)
    stmt = (
        select(ApiKey.id, ApiKey.user_id, User.id, valid)
        .select_from(ApiKey)
        .outerjoin(User, ApiKey.user_id == User.id)
        .where(
            ApiKey.api_key == key,
            ApiKey.key_type == key_type
            if key_type is not None
            else ApiKey.key_type.in_(["default", "grocy-next"]),
        )
    )
    identity = (await session.execute(stmt)).first()
    if identity is None:
        raise UnauthorizedError("Invalid API key")
    api_key_id, user_id, existing_user_id, is_valid = identity
    if key_type not in {"special-purpose-calendar-ical", "calendar"}:
        try:
            imported = await session.scalar(
                select(ImportedApiKey.api_key_id).where(ImportedApiKey.api_key_id == api_key_id)
            )
        except OperationalError:
            imported = None
        if imported is not None:
            expires = await session.scalar(select(ApiKey.expires).where(ApiKey.id == api_key_id))
            if expires is None:
                raise UnauthorizedError("Invalid API key")
    if not is_valid:
        raise UnauthorizedError("API key expired")
    stamp = datetime.now(server_timezone()).replace(tzinfo=None)
    await session.execute(
        update(ApiKey)
        .where(ApiKey.api_key == key)
        .values(last_used=stamp)
        .execution_options(**AUTHENTICATION_WRITE)
    )
    await session.commit()
    if existing_user_id is None:
        raise MissingKeyUser("Invalid API key")
    return await actor_for_user(session, user_id, key=key)


async def key_actor(session: AsyncSession, key: str, key_type: str) -> Actor | None:
    """The actor of a valid key, or None so that the caller can try its next credential."""
    try:
        return await authenticate_key(session, key, key_type=key_type)
    except MissingKeyUser:
        raise
    except UnauthorizedError:
        return None


async def actor_for_user(
    session: AsyncSession, user_id: int, *, key: str | None = None, allow_missing: bool = False
) -> Actor:
    result = await session.execute(select(User.username).where(User.id == user_id))
    username = result.scalar_one_or_none() if allow_missing else result.scalar_one()
    session.info["actor_user_id"] = user_id
    ids = set(
        (
            await session.execute(
                select(UserPermission.permission_id).where(UserPermission.user_id == user_id)
            )
        )
        .scalars()
        .all()
    )
    return Actor(
        user_id=user_id,
        username=username or "",
        api_key=key,
        is_admin=1 in ids,
        permissions=resolve_permissions(ids),
    )
