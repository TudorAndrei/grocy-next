"""Start and stop the database and the PHP workers around the application or the MCP server."""

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from grocy.compatibility.http_request import NativeHttpRequests
from grocy.compatibility.native_runtime import set_native_http
from grocy.compatibility.purifier import PhpActionWorker
from grocy.core.config import get_settings, setup_token
from grocy.db.session import close_engines, get_session_factory, prepare_database
from grocy.domains.users.credentials import has_ever_had_users
from grocy.seed import ensure_default_location, seed_if_empty


@asynccontextmanager
async def lifespan(_app: FastAPI | None = None) -> AsyncGenerator[None]:
    settings = get_settings()
    engine = await prepare_database(upgrade=settings.auto_create_schema)
    if settings.seed_demo_data:
        async with get_session_factory()() as session:
            await seed_if_empty(session, api_key=settings.dev_open_api_key)
    async with get_session_factory()() as session:
        if not await has_ever_had_users(session):
            logging.getLogger("grocy.setup").warning(
                "No users exist. Open the web UI and enter setup token: %s", setup_token()
            )
    if not settings.feature_enabled("STOCK_LOCATION_TRACKING"):
        async with get_session_factory()() as session:
            await ensure_default_location(session)
    http = None
    if settings.use_native_php:
        http = NativeHttpRequests(settings.php_executable, settings.datapath.resolve())
        # Fail at startup, not at the first request, when PHP or its extensions are missing.
        check = PhpActionWorker(settings.php_executable)
        await check.start()
        await check.close()
    try:
        if _app is not None:
            set_native_http(_app, http)
        yield
    finally:
        if http is not None:
            await http.close()
        # A settings change during the lifespan removes this engine from the registry
        # that close_engines() disposes, so it is disposed here as well.
        await engine.dispose()
        await close_engines()
