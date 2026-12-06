"""The settings every native page document receives with its data."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from grocy.domains.system.service import SystemService
from grocy.domains.users import settings as user_settings


async def page_context(session: AsyncSession, user_id: int, locale: str) -> dict[str, Any]:
    return {
        "user_settings": await user_settings.all_settings(session, user_id),
        "config": SystemService(session).config(locale),
        "locale": locale,
    }
