"""Administrator bootstrap and API key creation.

Two key formats exist on purpose. Application keys use token_urlsafe(32) and the
grocy-next key type. Native Grocy keys use the 50-character Grocy alphabet and
the fixed Grocy expiry, so the native API and the iCal sharing link see the same
values as in Grocy.
"""

import secrets
import string
import time
from datetime import datetime
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from grocy.core.time import server_timezone
from grocy.db.models.users import ApiKey, User, UserPermission

ADMIN_PERMISSION_ID = 1
KEY_TYPE = "grocy-next"
NATIVE_KEY_EXPIRY = "2999-12-31 23:59:59"
BOOTSTRAP_KEY_DESCRIPTION = "Bootstrap development key"

SESSION_COOKIE = "grocy_session"
SESSION_LIFETIME = 2592000  # Grocy's 30 days, in seconds
# Grocy's "stay logged in" cookie and session expire at the end of 32-bit time.
PERMANENT_SESSION_EXPIRY = 2147483647

_NATIVE_KEY_CHARACTERS = string.digits + string.ascii_lowercase + string.ascii_uppercase
_SESSION_KEY_CHARACTERS = string.ascii_letters + string.digits


def application_key() -> str:
    return secrets.token_urlsafe(32)


def native_key() -> str:
    return "".join(secrets.choice(_NATIVE_KEY_CHARACTERS) for _ in range(50))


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
        key_type=KEY_TYPE,
        description=description,
        expires=expires,
    )
    session.add(row)
    return row


async def create_native_key(
    session: AsyncSession,
    user_id: int,
    *,
    key_type: str = "default",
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


async def create_session(
    session: AsyncSession, user_id: int, expires_at: float | None = None
) -> str:
    """Add a browser session row (SessionService::CreateSession); the caller commits."""
    key = "".join(secrets.choice(_SESSION_KEY_CHARACTERS) for _ in range(50))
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
