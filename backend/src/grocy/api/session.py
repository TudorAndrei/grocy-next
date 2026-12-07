"""The database session of one HTTP request."""

from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from grocy.core.request_context import bound_session
from grocy.core.routing import READ_METHODS
from grocy.db.session import get_session_factory
from grocy.db.session_info import begin_write


async def get_db_session(request: Request) -> AsyncGenerator[AsyncSession]:
    if session := bound_session(request):
        yield session
        return
    async with get_session_factory()() as session:
        if request.method not in READ_METHODS:
            await begin_write(session)
        yield session


DbSession = Annotated[AsyncSession, Depends(get_db_session)]
