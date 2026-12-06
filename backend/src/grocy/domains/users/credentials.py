"""Administrator bootstrap and API key creation.

Two key formats exist on purpose. Application keys use token_urlsafe(32) and the
grocy-next key type. Native Grocy keys use the 50-character Grocy alphabet and
the fixed Grocy expiry, so the native API and the iCal sharing link see the same
values as in Grocy.
"""

import secrets
import string
from datetime import datetime
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from grocy.db.models.users import ApiKey, User, UserPermission

ADMIN_PERMISSION_ID = 1
KEY_TYPE = "grocy-next"
NATIVE_KEY_EXPIRY = "2999-12-31 23:59:59"
BOOTSTRAP_KEY_DESCRIPTION = "Bootstrap development key"

_NATIVE_KEY_CHARACTERS = string.digits + string.ascii_lowercase + string.ascii_uppercase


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
