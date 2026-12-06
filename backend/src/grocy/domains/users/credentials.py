"""API keys, sessions, logins, administrator bootstrap, and the actor of a credential.

Two key formats exist on purpose. Application keys use token_urlsafe(32) and the
grocy-next key type. Native Grocy keys use the 50-character Grocy alphabet and
the fixed Grocy expiry, so the native API and the iCal sharing link see the same
values as in Grocy.
"""

import secrets
import string
import time
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import delete, func, or_, select, text, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from grocy.core.actor import Actor
from grocy.core.config import get_settings, setup_token
from grocy.core.errors import ConflictError, GrocyError, NotFoundError, UnauthorizedError
from grocy.core.permissions import resolve_permissions
from grocy.core.time import server_now, server_timezone, utc_now
from grocy.db.change_signal import AUTHENTICATION_WRITE
from grocy.db.models.users import ApiKey, ImportedApiKey, User, UserPermission
from grocy.db.session_info import set_actor_user_id
from grocy.domains.users.ldap import DirectoryUser
from grocy.domains.users.ldap import authenticate_user as authenticate_directory_user
from grocy.domains.users.passwords import hash_password, verify_password


class KeyType(StrEnum):
    """The api_keys.key_type values."""

    NATIVE = "default"
    APPLICATION = "grocy-next"
    # Calendar subscription keys of earlier Grocy Next releases.
    CALENDAR = "calendar"
    # The key of Grocy's calendar sharing link.
    ICAL = "special-purpose-calendar-ical"


def extension_type(key_type: KeyType) -> KeyType:
    """The Grocy Next key type that is also accepted where Grocy accepts `key_type`."""
    return KeyType.CALENDAR if key_type is KeyType.ICAL else KeyType.APPLICATION


def key_candidates(
    header: Any, query_key: Any, secret: Any = None, *, calendar_feed: bool
) -> list[tuple[Any, KeyType]]:
    """The keys of a request in Grocy's order, each with the Grocy key type it selects.

    Each caller tries a candidate as its Grocy type first, then as extension_type().
    """
    candidates = [(header, KeyType.NATIVE), (query_key, KeyType.NATIVE)]
    if calendar_feed:
        candidates.append((secret, KeyType.ICAL))
    return candidates


ADMIN_PERMISSION_ID = 1
NATIVE_KEY_EXPIRY = "2999-12-31 23:59:59"
BOOTSTRAP_KEY_DESCRIPTION = "Bootstrap development key"

SESSION_COOKIE = "grocy_session"
SESSION_LIFETIME = 2592000  # Grocy's 30 days, in seconds
# Grocy's "stay logged in" cookie and session expire at the end of 32-bit time.
PERMANENT_SESSION_EXPIRY = 2147483647

_KEY_CHARACTERS = string.digits + string.ascii_lowercase + string.ascii_uppercase


def application_key() -> str:
    return secrets.token_urlsafe(32)


def native_key() -> str:
    return "".join(secrets.choice(_KEY_CHARACTERS) for _ in range(50))


def create_api_key(
    session: AsyncSession,
    user_id: int,
    *,
    api_key: str | None = None,
    description: str | None = None,
    expires: datetime | None = None,
) -> ApiKey:
    """Add an application key; the caller commits."""
    row = ApiKey(
        user_id=user_id,
        api_key=api_key or application_key(),
        key_type=KeyType.APPLICATION,
        description=description,
        expires=expires,
    )
    session.add(row)
    return row


async def application_keys(session: AsyncSession) -> list[ApiKey]:
    return list((await session.execute(select(ApiKey).order_by(ApiKey.id))).scalars().all())


async def create_user_key(
    session: AsyncSession,
    user_id: int,
    *,
    description: str | None,
    expires: datetime | None,
) -> ApiKey:
    """Add an application key for an existing user, with the expiry in UTC; the caller commits."""
    if await session.get(User, user_id) is None:
        raise NotFoundError("User not found")
    if expires and expires.tzinfo:
        expires = expires.astimezone(UTC).replace(tzinfo=None)
    return create_api_key(session, user_id, description=description, expires=expires)


async def delete_key(session: AsyncSession, key_id: int, *, current_key: str | None) -> None:
    """Remove a key other than the one of the current request; the caller commits."""
    row = await session.get(ApiKey, key_id)
    if row is None:
        raise NotFoundError("API key not found")
    if row.api_key == current_key:
        raise GrocyError("Cannot delete the API key used for this request")
    await session.delete(row)


async def create_native_key(
    session: AsyncSession,
    user_id: int,
    *,
    key_type: KeyType = KeyType.NATIVE,
    description: str | None = None,
) -> tuple[int | None, str]:
    """Add a Grocy-format key (ApiKeyService::CreateApiKey); the caller commits."""
    key = native_key()
    connection = await session.connection()
    result = await connection.execute(
        text(
            "INSERT INTO api_keys(api_key,user_id,expires,key_type,description) "
            "VALUES(:key,:user_id,:expires,:key_type,:description)"
        ),
        {
            "key": key,
            "user_id": user_id,
            "expires": NATIVE_KEY_EXPIRY,
            "key_type": key_type,
            "description": description,
        },
    )
    return result.lastrowid, key


async def create_admin(session: AsyncSession, **fields: Any) -> User:
    """Add a user with the administrator permission; the caller commits."""
    user = User(**fields)
    session.add(user)
    await session.flush()
    session.add(UserPermission(user_id=user.id, permission_id=ADMIN_PERMISSION_ID))
    return user


async def create_first_admin(
    session: AsyncSession,
    token: str,
    *,
    username: str,
    password: str,
    first_name: str | None,
    last_name: str | None,
) -> User:
    """Create the first administrator when the setup token matches; the caller commits.

    Write sessions hold the SQLite write lock, so two first-run requests cannot both pass.
    """
    if await has_ever_had_users(session):
        raise ConflictError("Setup is already complete")
    if not secrets.compare_digest(token.strip(), setup_token()):
        raise GrocyError("Invalid setup token", status_code=403, code="forbidden")
    return await create_admin(
        session,
        username=username.strip(),
        first_name=first_name,
        last_name=last_name,
        password=await run_in_threadpool(hash_password, password),
    )


async def has_ever_had_users(session: AsyncSession) -> bool:
    user_count = await session.scalar(select(func.count()).select_from(User))
    if user_count and user_count > 0:
        return True
    has_sequence = await session.scalar(
        text("SELECT 1 FROM sqlite_master WHERE name='sqlite_sequence'")
    )
    # Deletion of the last user must not create a replacement on restart.
    return bool(
        has_sequence
        and await session.scalar(
            text("SELECT seq FROM sqlite_sequence WHERE name='users' AND seq > 0")
        )
    )


async def first_user_id(session: AsyncSession) -> int | None:
    """The user that open modes and disabled authentication act as."""
    return await session.scalar(select(User.id).order_by(User.id).limit(1))


async def user_id_by_name(session: AsyncSession, username: str) -> int | None:
    return await session.scalar(select(User.id).where(User.username == username).limit(1))


async def password_login(
    session: AsyncSession, username: str, password: str
) -> User | DirectoryUser | None:
    """The user of a valid username and password, from the directory in LDAP mode."""
    if get_settings().auth_mode.uses_directory:
        return await authenticate_directory_user(session, username, password)
    user = await session.scalar(select(User).where(User.username == username.strip()))
    stored = user.password if user is not None else None
    valid = await run_in_threadpool(verify_password, password, stored)
    return user if valid else None


async def end_login(
    session: AsyncSession, user_id: int, *, api_key: str | None, session_key: str | None
) -> None:
    """Remove the login's application key and browser session; the caller commits."""
    if api_key:
        await session.execute(
            delete(ApiKey).where(ApiKey.api_key == api_key, ApiKey.key_type == KeyType.APPLICATION)
        )
    if session_key:
        await session.execute(
            text("DELETE FROM sessions WHERE session_key=:key AND user_id=:user"),
            {"key": session_key, "user": user_id},
        )


async def create_session(
    session: AsyncSession, user_id: int, expires_at: float | None = None
) -> str:
    """Add a browser session row (SessionService::CreateSession); the caller commits."""
    key = "".join(secrets.choice(_KEY_CHARACTERS) for _ in range(50))
    expiry = time.time() + SESSION_LIFETIME if expires_at is None else expires_at
    await session.execute(
        text("INSERT INTO sessions(session_key,user_id,expires) VALUES (:key,:user,:expires)"),
        {
            "key": key,
            "user": user_id,
            "expires": datetime.fromtimestamp(expiry, server_timezone()).strftime(
                "%Y-%m-%d %H:%M:%S"
            ),
        },
    )
    return key


class MissingKeyUser(UnauthorizedError):
    """A selected credential has no user, so no later credential can replace it."""


async def authenticate_key(
    session: AsyncSession, key: str, *, key_type: KeyType | None = None
) -> Actor:
    """The actor of a key with Grocy Next's expiry rules: none, or later than now in UTC.

    Without `key_type` a native or an application key matches. Grocy's own key rules
    are compatibility.auth.select_key.
    """
    types = [key_type] if key_type is not None else [KeyType.NATIVE, KeyType.APPLICATION]
    stmt = (
        select(
            ApiKey.id,
            ApiKey.user_id,
            User.id,
            or_(ApiKey.expires.is_(None), ApiKey.expires >= utc_now()),
            ApiKey.expires.is_(None),
        )
        .select_from(ApiKey)
        .outerjoin(User, ApiKey.user_id == User.id)
        .where(ApiKey.api_key == key, ApiKey.key_type.in_(types))
    )
    identity = (await session.execute(stmt)).first()
    if identity is None:
        raise UnauthorizedError("Invalid API key")
    key_id, user_id, existing_user_id, is_valid, never_expires = identity
    # A key imported from Grocy always has an expiry there.
    if key_type is not KeyType.CALENDAR and never_expires and await _imported(session, key_id):
        raise UnauthorizedError("Invalid API key")
    if not is_valid:
        raise UnauthorizedError("API key expired")
    # Grocy writes last_used in server-local time.
    await session.execute(
        update(ApiKey)
        .where(ApiKey.api_key == key)
        .values(last_used=server_now())
        .execution_options(**AUTHENTICATION_WRITE)
    )
    await session.commit()
    if existing_user_id is None:
        raise MissingKeyUser("Invalid API key")
    return await actor_for_user(session, user_id, key=key)


async def _imported(session: AsyncSession, key_id: int) -> bool:
    try:
        found = await session.scalar(
            select(ImportedApiKey.api_key_id).where(ImportedApiKey.api_key_id == key_id)
        )
    except OperationalError:
        # Revision 0023 adds the table. With AUTO_CREATE_SCHEMA off, the application can
        # serve an older database before its upgrade, and that has no imported keys.
        return False
    return found is not None


async def key_actor(session: AsyncSession, key: str, key_type: KeyType) -> Actor | None:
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
    set_actor_user_id(session, user_id)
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
        is_admin=ADMIN_PERMISSION_ID in ids,
        permissions=resolve_permissions(ids),
    )
