"""SQL functions that the pinned Grocy views and native queries call."""

import sqlite3
from typing import Any

from sqlalchemy import event
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session, SessionTransaction

from grocy.compatibility.sqlite_functions import register_sqlite_functions
from grocy.core.config import get_settings
from grocy.db.session_info import actor_user_id, native_user_defaults

_STATE = "grocy_user_settings"


class _UserSettings:
    """grocy_user_setting(key) for the session that currently uses one connection.

    The values are read at most once per statement, so a pooled connection never
    keeps the settings of an earlier session.
    """

    def __init__(self, database: sqlite3.Connection) -> None:
        self._database = database
        self.session: Session | None = None
        self.values: dict[str, Any] | None = None

    def __call__(self, key: str) -> Any:
        if self.values is None:
            self.values = self._read()
        return self.values.get(key)

    def _read(self) -> dict[str, Any]:
        defaults = get_settings().user_defaults()
        if self.session is None:
            # Migrations and the importer have no request user.
            return defaults
        rows = self._database.execute(
            "SELECT key, value FROM user_settings WHERE user_id = ?",
            (actor_user_id(self.session),),
        )
        return {**defaults, **native_user_defaults(self.session), **dict(rows.fetchall())}


def register_query_functions(dbapi_connection: Any, database: sqlite3.Connection, record: Any):
    register_sqlite_functions(dbapi_connection)
    state = _UserSettings(database)
    record.info[_STATE] = state
    dbapi_connection.create_function("grocy_user_setting", 1, state)


def _state(connection: Connection) -> _UserSettings | None:
    return connection.connection.info.get(_STATE)


def track_statements(engine: Engine) -> None:
    @event.listens_for(engine, "before_cursor_execute")
    def _new_statement(connection: Connection, *_args: Any) -> None:
        if state := _state(connection):
            state.values = None

    @event.listens_for(engine, "checkin")
    def _released(_dbapi_connection: Any, record: Any) -> None:
        if state := record.info.get(_STATE):
            state.session = None
            state.values = None


@event.listens_for(Session, "after_begin")
def _bind_session(session: Session, _transaction: SessionTransaction, connection: Connection):
    if state := _state(connection):
        state.session = session
        state.values = None
