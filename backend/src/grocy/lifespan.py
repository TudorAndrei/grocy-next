"""Start and stop the database and the PHP workers around the application or the MCP server."""

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from grocy.compatibility.http_request import NativeHttpRequests
from grocy.compatibility.purifier import InputPurifier
from grocy.core.config import get_settings, setup_token
from grocy.db.models.catalog import Location
from grocy.db.seed import has_ever_had_users, seed_if_empty
from grocy.db.session import (
    close_engines,
    configure_sqlite,
    get_engine,
    get_session_factory,
    upgrade_schema,
)


@asynccontextmanager
async def lifespan(_app: FastAPI | None = None) -> AsyncGenerator[None]:
    settings = get_settings()
    if settings.active_database_url().startswith("sqlite"):
        db_path = settings.active_database_url().split("///")[-1]
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    engine = get_engine(settings)
    await configure_sqlite(engine, settings)
    if settings.auto_create_schema:
        await upgrade_schema(engine)
    if settings.seed_demo_data:
        factory = get_session_factory(settings)
        async with factory() as session:
            await seed_if_empty(session, api_key=settings.dev_open_api_key)
    async with get_session_factory(settings)() as session:
        if not await has_ever_had_users(session):
            logging.getLogger("grocy.setup").warning(
                "No users exist. Open the web UI and enter setup token: %s", setup_token()
            )
    if not settings.feature_enabled("STOCK_LOCATION_TRACKING"):
        async with get_session_factory(settings)() as session:
            if await session.get(Location, 1) is None:
                session.add(Location(id=1, name="Default"))
                await session.commit()
    purifier = None
    http = None
    if settings.use_native_php:
        purifier = InputPurifier(settings.php_executable)
        http = NativeHttpRequests(settings.php_executable, settings.datapath.resolve())
        await purifier.start()
    try:
        if _app is not None:
            _app.state.input_purifier = purifier
            _app.state.native_http = http
        yield
    finally:
        if http is not None:
            await http.close()
        if purifier is not None:
            await purifier.close()
        await close_engines(engine)
