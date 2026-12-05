"""Register the query functions of the pinned Grocy read models."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncSession

from grocy.core.config import get_settings
from grocy.db.models.settings import UserSetting


def register_compatibility_functions(
    connection: Connection, settings: dict[str, Any] | None = None
) -> None:
    values = get_settings().user_defaults() if settings is None else settings
    database: Any = connection.connection.dbapi_connection
    database.create_function("grocy_user_setting", 1, lambda key: values.get(key))


async def configure_compatibility_queries(session: AsyncSession) -> None:
    user_id = session.info.get("actor_user_id", 1)
    rows = await session.execute(
        select(UserSetting.key, UserSetting.value).where(UserSetting.user_id == user_id)
    )
    settings = {
        **get_settings().user_defaults(),
        **session.info.get("native_user_defaults", {}),
        **{key: value for key, value in rows},
    }

    connection = await session.connection()
    await connection.run_sync(register_compatibility_functions, settings)
