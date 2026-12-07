"""SQL functions that the pinned Grocy views and native queries call."""

import math
import sqlite3
from functools import lru_cache
from typing import Any

import regex
from sqlalchemy import event
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session, SessionTransaction

from grocy.core.config import get_settings
from grocy.db.session_info import actor_user_id, native_user_defaults

_STATE = "grocy_user_settings"


@lru_cache(maxsize=256)
def _compile(pattern: str) -> regex.Pattern:
    return regex.compile(pattern, regex.VERSION1 | regex.DOTALL)


def _regexp(pattern: Any, value: Any) -> int:
    try:
        if isinstance(pattern, bytes):
            pattern = pattern.decode()
        else:
            pattern = "" if pattern is None else str(pattern)
        value = value.decode() if isinstance(value, bytes) else "" if value is None else str(value)
        return int(_compile(pattern).search(value, timeout=1) is not None)
    except (regex.error, UnicodeDecodeError, TimeoutError):
        return 0


def _ceil(value: Any) -> float:
    number = float(value) if value is not None else 0.0
    return float(math.ceil(number)) if math.isfinite(number) else number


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
    dbapi_connection.create_function("regexp", 2, _regexp, deterministic=True)
    dbapi_connection.create_function("ceil", 1, _ceil, deterministic=True)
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
