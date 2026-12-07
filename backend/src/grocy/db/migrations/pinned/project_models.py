"""Project tables as the application models declared them at revision 20261111_0027."""

import json
from collections.abc import Iterable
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


def grant_admin_to_users_without_permissions(connection: Connection) -> None:
    connection.exec_driver_sql(
        "INSERT INTO user_permissions (user_id, permission_id) "
        "SELECT id, 1 FROM users WHERE NOT EXISTS "
        "(SELECT 1 FROM user_permissions WHERE user_id = users.id)"
    )


def source_snapshot(database: Path) -> Path:
    """The read-only copy of the Grocy source database that an import keeps beside its target."""
    return database.with_suffix(database.suffix + ".source.sqlite")


def record_imported_api_keys(connection: Connection, keys: Iterable[tuple[int, str]]) -> None:
    """Mark saved keys that came from a Grocy source database as native credentials."""
    for key_id, key in keys:
        connection.exec_driver_sql(
            "INSERT OR IGNORE INTO grocy_imported_api_keys(api_key_id) "
            "SELECT id FROM api_keys WHERE id=? AND api_key=?",
            (key_id, key),
        )
