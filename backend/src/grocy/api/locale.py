"""The request's language, read once for every route."""

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from grocy.domains.system.service import SystemService


def accept_language(request: Request) -> str:
    """All Accept-Language headers joined with commas, as the PHP server variable holds them."""
    return ",".join(request.headers.getlist("accept-language"))


async def request_locale(request: Request, session: AsyncSession, user_id: int | None) -> str:
    return await SystemService(session).locale(user_id, accept_language(request))
