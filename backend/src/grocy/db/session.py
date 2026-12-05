from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Request
from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool

from grocy.compatibility.sqlite_functions import register_sqlite_functions
from grocy.core.config import Settings, get_settings
from grocy.db.change_signal import ChangeTrackedSession, install_change_signal
from grocy.db.session_info import begin_write

_engines: dict[str, AsyncEngine] = {}
_session_factories: dict[str, async_sessionmaker[AsyncSession]] = {}


def reset_engine() -> None:
    _engines.clear()
    _session_factories.clear()


async def close_engines(startup_engine: AsyncEngine) -> None:
    engines = {*_engines.values(), startup_engine}
    reset_engine()
    for engine in engines:
        await engine.dispose()


def _native_text(value: bytes) -> str | bytes | None:
    try:
        return value.decode() or None
    except UnicodeDecodeError:
        # PDO fetches invalid UTF-8 as bytes; JSON encoding decides whether it is valid.
        return value


def get_engine(settings: Settings | None = None) -> AsyncEngine:
    cfg = settings or get_settings()
    url = cfg.active_database_url()
    if url not in _engines:
        connect_args: dict[str, object] = {}
        engine_kwargs: dict[str, object] = {}
        if url.startswith("sqlite"):
            connect_args["timeout"] = cfg.database_busy_timeout_ms / 1000
            connect_args["check_same_thread"] = False
            if ":memory:" in url:
                engine_kwargs["poolclass"] = StaticPool
        engine = create_async_engine(
            url,
            connect_args=connect_args,
            **engine_kwargs,
        )
        _engines[url] = engine
        _session_factories[url] = async_sessionmaker(
            engine, expire_on_commit=False, sync_session_class=ChangeTrackedSession
        )
        if url.startswith("sqlite"):
            if engine.url.database and engine.url.database != ":memory:":
                from pathlib import Path

                install_change_signal(
                    engine.sync_engine,
                    Path(engine.url.database),
                    cfg.database_busy_timeout_ms / 1000,
                )

            @event.listens_for(engine.sync_engine, "connect")
            def configure_connection(connection: Any, _record: Any) -> None:
                register_sqlite_functions(connection)
                # Grocy uses PDO::NULL_EMPTY_STRING when it reads SQLite text.
                connection.driver_connection.text_factory = _native_text
                cursor = connection.cursor()
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.execute(f"PRAGMA busy_timeout={cfg.database_busy_timeout_ms}")
                cursor.close()

    return _engines[url]


def get_session_factory(settings: Settings | None = None) -> async_sessionmaker[AsyncSession]:
    cfg = settings or get_settings()
    get_engine(cfg)
    return _session_factories[cfg.active_database_url()]


async def get_db_session(request: Request) -> AsyncGenerator[AsyncSession]:
    if session := getattr(request.state, "grocy_session", None):
        yield session
        return
    async with get_session_factory()() as session:
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            await begin_write(session)
        yield session


async def configure_sqlite(engine: AsyncEngine, settings: Settings) -> None:
    if not settings.active_database_url().startswith("sqlite"):
        return
    async with engine.begin() as conn:
        await conn.exec_driver_sql("PRAGMA foreign_keys=ON")
        if settings.database_wal and ":memory:" not in settings.active_database_url():
            await conn.exec_driver_sql("PRAGMA journal_mode=WAL")
        await conn.exec_driver_sql(f"PRAGMA busy_timeout={settings.database_busy_timeout_ms}")


@asynccontextmanager
async def migration_connection(engine: AsyncEngine) -> AsyncGenerator[AsyncConnection]:
    async with engine.connect() as connection:
        sqlite = engine.dialect.name == "sqlite"
        if sqlite:
            # SQLite batch rebuilds require this setting before the transaction starts.
            await connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
            await connection.commit()
        try:
            async with connection.begin():
                if sqlite:
                    # Include DDL in the transaction, including on legacy sqlite3 control.
                    await connection.exec_driver_sql("BEGIN IMMEDIATE")

                yield connection
        finally:
            if sqlite:
                await connection.exec_driver_sql("PRAGMA foreign_keys=ON")
                await connection.commit()


async def upgrade_schema(engine: AsyncEngine | None = None) -> None:
    from pathlib import Path

    from alembic import command
    from alembic.config import Config

    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    eng = engine or get_engine()
    async with migration_connection(eng) as connection:

        def upgrade(sync_connection):
            config.attributes["connection"] = sync_connection
            command.upgrade(config, "head")

        await connection.run_sync(upgrade)
