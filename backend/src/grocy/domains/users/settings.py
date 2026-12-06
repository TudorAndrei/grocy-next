"""A user's settings: the reads, Grocy's single-setting writes, and the v2 bulk writes.

The two write forms keep different encodings on purpose. Grocy's SetUserSetting saves
the value that PHP binds (an array goes to the missing value_id column, as in Grocy).
The v2 bulk write takes typed JSON values and saves each one as text.
"""

import json
import math
import re
from datetime import datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from grocy.compatibility.input import database_errors
from grocy.core.config import get_settings
from grocy.core.errors import GrocyError
from grocy.core.time import server_timestamp
from grocy.db.models.settings import UserSetting


async def all_settings(session: AsyncSession, user_id: int) -> dict[str, Any]:
    """The defaults merged with the stored settings, with PHP's array key renumbering."""
    result = await session.execute(
        text('SELECT "key",value FROM user_settings WHERE user_id=:user_id'),
        {"user_id": user_id},
    )
    settings = get_settings().user_defaults()
    next_index = 0
    for key, value in result:
        if re.fullmatch(r"0|-?[1-9][0-9]*", key) and -(2**63) <= int(key) < 2**63:
            key = str(next_index)
            next_index += 1
        settings[key] = value
    return settings


async def setting(session: AsyncSession, user_id: int, key: str) -> Any:
    result = await session.execute(
        text('SELECT value FROM user_settings WHERE user_id=:user_id AND "key"=:key'),
        {"user_id": user_id, "key": key},
    )
    row = result.first()
    return row[0] if row is not None else get_settings().user_defaults().get(key)


async def set_setting(session: AsyncSession, user_id: int, key: str, value: Any) -> None:
    """Grocy's SetUserSetting; it commits."""
    async with database_errors(session):
        existing = await session.scalar(
            text('SELECT id FROM user_settings WHERE user_id=:user_id AND "key"=:key'),
            {"user_id": user_id, "key": key},
        )
        column = "value_id" if isinstance(value, (dict, list)) else "value"
        statement = (
            f'INSERT INTO user_settings(user_id,"key",{column}) VALUES (:user_id,:key,:value)'
            if existing is None
            else f"UPDATE user_settings SET {column}=:value,row_updated_timestamp=:updated "
            "WHERE id=:id"
        )
        await session.execute(
            text(statement),
            {
                "id": existing,
                "user_id": user_id,
                "key": key,
                "value": None if isinstance(value, (dict, list)) else value,
                "updated": server_timestamp(),
            },
        )
        await session.commit()
        session.expire_all()


async def delete_setting(session: AsyncSession, user_id: int, key: str) -> None:
    """Grocy's DeleteUserSetting; it commits."""
    async with database_errors(session):
        await session.execute(
            text('DELETE FROM user_settings WHERE user_id=:user_id AND "key"=:key'),
            {"user_id": user_id, "key": key},
        )
        await session.commit()
        session.expire_all()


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
