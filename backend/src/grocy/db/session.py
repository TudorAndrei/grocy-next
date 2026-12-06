import sqlite3
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, NamedTuple

from alembic import command
from alembic.config import Config
from fastapi import Request
from sqlalchemy import Engine, event
from sqlalchemy.engine import URL, Connection, make_url
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import Pool, StaticPool

from grocy.core.config import Settings, get_settings
from grocy.core.request_context import bound_session
from grocy.db.change_signal import ChangeTrackedSession, install_change_signal
from grocy.db.query_functions import register_query_functions, track_statements
from grocy.db.session_info import begin_write

MIGRATIONS = Path(__file__).with_name("migrations")


class _Database(NamedTuple):
    engine: AsyncEngine
    sessions: async_sessionmaker[AsyncSession]


_databases: dict[str, _Database] = {}


def sqlite_file(url: str | URL) -> Path | None:
    """The database file of a SQLite URL, or None for an in-memory database."""
    database = make_url(url).database
    return Path(database) if database and database != ":memory:" else None


def reset_engine() -> None:
    _databases.clear()


async def close_engines() -> None:
    databases = list(_databases.values())
    reset_engine()
    for database in databases:
        await database.engine.dispose()


def _native_text(value: bytes) -> str | bytes | None:
    try:
        return value.decode() or None
    except UnicodeDecodeError:
        # PDO fetches invalid UTF-8 as bytes; JSON encoding decides whether it is valid.
        return value


def _configure_connection(dbapi_connection: Any, record: Any) -> None:
    driver = getattr(dbapi_connection, "driver_connection", dbapi_connection)
    database: sqlite3.Connection = (
        driver if isinstance(driver, sqlite3.Connection) else driver._conn
    )
    register_query_functions(dbapi_connection, database, record)
    # Grocy uses PDO::NULL_EMPTY_STRING when it reads SQLite text.
    database.text_factory = _native_text
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def configure_engine(engine: Engine) -> None:
    """Prepare each new SQLite connection of an engine like an application connection."""
    event.listen(engine, "connect", _configure_connection)
    track_statements(engine)


def build_engine(settings: Settings, *, poolclass: type[Pool] | None = None) -> AsyncEngine:
    url = settings.active_database_url()
    path = sqlite_file(url)
    engine = create_async_engine(
        url,
        connect_args={
            "timeout": settings.database_busy_timeout_ms / 1000,
            "check_same_thread": False,
        },
        poolclass=poolclass or (StaticPool if path is None else None),
    )
    configure_engine(engine.sync_engine)
    if path is not None:
        install_change_signal(engine.sync_engine, path, settings.database_busy_timeout_ms / 1000)
    return engine


def _database(settings: Settings | None = None) -> _Database:
    cfg = settings or get_settings()
    url = cfg.active_database_url()
    if url not in _databases:
        engine = build_engine(cfg)
        _databases[url] = _Database(
            engine,
            async_sessionmaker(
                engine, expire_on_commit=False, sync_session_class=ChangeTrackedSession
            ),
        )
    return _databases[url]


def get_engine(settings: Settings | None = None) -> AsyncEngine:
    return _database(settings).engine


def get_session_factory(settings: Settings | None = None) -> async_sessionmaker[AsyncSession]:
    return _database(settings).sessions


async def get_db_session(request: Request) -> AsyncGenerator[AsyncSession]:
    if session := bound_session(request):
        yield session
        return
    async with get_session_factory()() as session:
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            await begin_write(session)
        yield session


async def configure_sqlite(engine: AsyncEngine, settings: Settings) -> None:
    if settings.database_wal and sqlite_file(settings.active_database_url()) is not None:
        async with engine.begin() as conn:
            await conn.exec_driver_sql("PRAGMA journal_mode=WAL")


@asynccontextmanager
async def migration_connection(engine: AsyncEngine) -> AsyncGenerator[AsyncConnection]:
    async with engine.connect() as connection:
        # SQLite batch rebuilds require this setting before the transaction starts.
        await connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        await connection.commit()
        try:
            async with connection.begin():
                # Include DDL in the transaction, including on legacy sqlite3 control.
                await connection.exec_driver_sql("BEGIN IMMEDIATE")
                yield connection
        finally:
            await connection.exec_driver_sql("PRAGMA foreign_keys=ON")
            await connection.commit()


def run_migrations(connection: Connection, revision: str = "head") -> None:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    config.attributes["connection"] = connection
    command.upgrade(config, revision)


async def upgrade_schema(engine: AsyncEngine | None = None) -> None:
    async with migration_connection(engine or get_engine()) as connection:
        await connection.run_sync(run_migrations)
