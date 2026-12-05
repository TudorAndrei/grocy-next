"""Project tables as the application models declared them at revision 20261111_0027."""

import json
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import inspect
from sqlalchemy.engine import Connection

_DATA = json.loads(Path(__file__).with_suffix(".json").read_text())

TABLES: dict[str, list[str]] = _DATA["tables"]
DROP: list[str] = _DATA["drop"]
# ALTER TABLE ... ADD COLUMN statements per table, in model metadata order.
COLUMNS: dict[str, dict[str, str]] = _DATA["columns"]


def create_table(connection: Connection, name: str) -> None:
    for statement in TABLES[name]:
        connection.exec_driver_sql(statement)


def create_missing_tables(connection: Connection, names: list[str]) -> None:
    missing = [name for name in names if not inspect(connection).has_table(name)]
    for name in missing:
        create_table(connection, name)


def add_column(connection: Connection, table: str, column: str) -> None:
    # A required timestamp receives the upgrade time as its default value.
    now = "'" + datetime.now(UTC).replace(tzinfo=None).isoformat(sep=" ") + "'"
    connection.exec_driver_sql(COLUMNS[table][column].replace(_DATA["now"], now))
