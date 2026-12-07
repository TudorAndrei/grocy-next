"""grocy_user_setting() answers for the session that runs the statement."""

from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from grocy.core.config import clear_settings_cache, get_settings
from grocy.db.session import build_engine
from grocy.db.session_info import set_actor_user_id

SETTING = "stock_due_soon_days"


async def test_pooled_connection_reads_the_current_session_user(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("GROCY_DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path / 'grocy.db'}")
    clear_settings_cache()
    engine = build_engine(get_settings())
    async with engine.begin() as connection:
        await connection.exec_driver_sql(
            "CREATE TABLE user_settings (user_id INTEGER, key TEXT, value TEXT)"
        )
        await connection.exec_driver_sql(
            f"INSERT INTO user_settings VALUES (1, '{SETTING}', '3'), (2, '{SETTING}', '9')"
        )
    sessions = async_sessionmaker(engine)
    query = text(f"SELECT grocy_user_setting('{SETTING}')")
    try:
        async with sessions() as session:
            set_actor_user_id(session, 2)
            assert await session.scalar(query) == "9"
        # The same pooled connection serves the next session.
        async with sessions() as session:
            assert await session.scalar(query) == "3"
        async with sessions() as session:
            set_actor_user_id(session, 2)
            assert await session.scalar(query) == "9"
            await session.execute(
                text(f"UPDATE user_settings SET value='12' WHERE user_id=2 AND key='{SETTING}'")
            )
            assert await session.scalar(query) == "12"
        async with engine.connect() as connection:
            default = get_settings().user_defaults()[SETTING]
            assert (await connection.scalar(query)) == default
    finally:
        await engine.dispose()
