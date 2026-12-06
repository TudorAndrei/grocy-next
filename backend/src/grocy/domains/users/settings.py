"""Bulk writes of one user's settings for the web client."""

import json
import math
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from grocy.core.config import get_settings
from grocy.core.errors import GrocyError
from grocy.db.models.settings import UserSetting


def _setting_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, float):
        if not math.isfinite(value):
            raise GrocyError("A setting number must be finite")
        return format(value, ".14g")
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return str(value)


async def _stored(session: AsyncSession, user_id: int) -> list[UserSetting]:
    statement = select(UserSetting).where(UserSetting.user_id == user_id)
    return list((await session.execute(statement)).scalars().all())


async def save_settings(
    session: AsyncSession, user_id: int, values: dict[str, Any]
) -> dict[str, Any]:
    """Store each value as text and return the defaults merged with every stored setting.

    The caller commits.
    """
    existing = {row.key: row for row in await _stored(session, user_id)}
    for key, value in values.items():
        stored = _setting_text(value)
        row = existing.get(key)
        if row is None:
            row = UserSetting(user_id=user_id, key=key, value=stored)
            existing[key] = row
            session.add(row)
        else:
            row.value = stored
            row.row_updated_timestamp = datetime.now()
    return {
        **get_settings().user_defaults(),
        **{row.key: row.value for row in existing.values()},
    }


async def delete_settings(session: AsyncSession, user_id: int) -> None:
    """Remove every stored setting of the user; the caller commits."""
    for row in await _stored(session, user_id):
        await session.delete(row)
