"""Copy supported Grocy tables into a new database and retain a source snapshot.

The importer migrates an empty database to IMPORT_REVISION with the normal
migrations, copies the source rows into it, and leaves the later revisions to
the first application start. Those revisions convert the copied rows (inverse
unit conversions, native triggers and internal recipes, key provenance from the
source snapshot next to the final database file). If the importer copied rows
into a head schema instead, the native triggers would change rows during the
copy and these conversions would not run.
"""

import os
import sqlite3
import tempfile
from collections.abc import Callable
from contextlib import closing
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import Date, DateTime, Table, Text, create_engine, literal
from sqlalchemy.engine import Connection

from grocy.db.imports.validate import validate_grocy_sqlite
from grocy.db.migrations.pinned import project_models
from grocy.db.migrations.pinned.grocy_4_5_0 import SCHEMA, legacy_field_ids
from grocy.db.models import Base
from grocy.db.session import configure_engine, run_migrations

IMPORT_REVISION = "20261015_0009"
_CONVERSION_CACHE = "cache__quantity_unit_conversions_resolved"

# Returns the row values to insert, or None to skip the source row.
type _RowAdapter = Callable[[dict[str, Any], sqlite3.Row], dict[str, Any] | None]


def _userfield_values(source: sqlite3.Connection, columns: set[str]) -> _RowAdapter:
    field_ids = {}
    if "field_id" not in columns:
        field_ids = legacy_field_ids(
            [
                tuple(row)
                for row in source.execute("SELECT entity,name,id FROM userfields ORDER BY id")
            ],
            [
                tuple(row)
                for row in source.execute("SELECT DISTINCT entity,name FROM userfield_values")
            ],
        )

    def adapt(values: dict[str, Any], row: sqlite3.Row) -> dict[str, Any] | None:
        if "field_id" not in columns:
            values["field_id"] = field_ids[row["entity"] or "", row["name"] or ""]
        if values.get("value") in {None, ""}:
            return None
        values["object_id"] = str(values["object_id"])
        if "entity" not in columns:
            definition = source.execute(
                "SELECT entity,name FROM userfields WHERE id=?", (values["field_id"],)
            ).fetchone()
            if definition is not None:
                values.update(entity=definition[0], name=definition[1])
        return values

    return adapt


def _recipe_positions(source: sqlite3.Connection, _columns: set[str]) -> _RowAdapter:
    def adapt(values: dict[str, Any], _row: sqlite3.Row) -> dict[str, Any] | None:
        if not values.get("qu_id"):
            unit = source.execute(
                "SELECT qu_id_stock FROM products WHERE id = ?", (values["product_id"],)
            ).fetchone()
            if unit:
                values["qu_id"] = unit[0]
        return values

    return adapt


_ROW_ADAPTERS: dict[str, Callable[[sqlite3.Connection, set[str]], _RowAdapter]] = {
    "userfield_values": _userfield_values,
    "recipes_pos": _recipe_positions,
}


def _copy_table(
    source: sqlite3.Connection,
    target: Connection,
    table: Table,
    columns: set[str],
    target_columns: set[str],
) -> int:
    adapter = _ROW_ADAPTERS.get(table.name)
    adapt = adapter(source, columns) if adapter else None
    count = 0
    for row in source.execute(f'SELECT * FROM "{table.name}"'):
        values: dict[str, Any] | None = {}
        for column in table.columns:
            if column.name not in columns or column.name not in target_columns:
                continue
            value = row[column.name]
            if (
                value is None
                and not column.nullable
                and (column.default is not None or column.server_default is not None)
            ):
                continue
            if isinstance(column.type, DateTime):
                # Import SQLite values without the runtime timestamp codec.
                # Native values can include fractions and PHP year 0000.
                value = literal(value, type_=Text())
            elif isinstance(value, str) and value and isinstance(column.type, Date):
                value = date.fromisoformat(value[:10])
            values[column.name] = value
        if adapt is not None:
            values = adapt(values, row)
        if values is None:
            continue
        target.execute(table.insert().values(**values))
        count += 1
    return count


def _columns(connection: sqlite3.Connection | Connection, table: str) -> list[str]:
    statement = f'PRAGMA table_info("{table}")'
    if isinstance(connection, Connection):
        return [row[1] for row in connection.exec_driver_sql(statement)]
    return [row[1] for row in connection.execute(statement)]


def import_grocy_sqlite(source: str | Path, destination: str | Path) -> dict:
    source_path, target = Path(source).resolve(), Path(destination).resolve()
    validation = validate_grocy_sqlite(source_path)
    if not validation.ok:
        raise ValueError("; ".join(validation.errors))
    if source_path == target or target.exists():
        raise ValueError("Destination must be a new database file")
    target.parent.mkdir(parents=True, exist_ok=True)
    snapshot = target.with_suffix(target.suffix + ".source.sqlite")
    if snapshot.exists():
        raise ValueError("Source snapshot path already exists")
    fd, temporary = tempfile.mkstemp(prefix=".grocy-import-", dir=target.parent)
    os.close(fd)
    engine = None
    copied, ignored = {}, {}
    source_tables: set[str] = set()
    snapshot_created = False
    try:
        with (
            closing(sqlite3.connect(source_path.as_uri() + "?mode=ro", uri=True)) as original,
            closing(sqlite3.connect(temporary)) as backup,
        ):
            # Backup includes committed WAL pages and supplies a consistent read snapshot.
            original.backup(backup)
        with closing(sqlite3.connect(temporary)) as saved:
            # Publish an exact source copy before creating the converted database.
            snapshot_fd = os.open(snapshot, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            os.close(snapshot_fd)
            snapshot_created = True
            with closing(sqlite3.connect(snapshot)) as backup:
                saved.backup(backup)
        Path(temporary).unlink()
        engine = create_engine(f"sqlite:///{temporary}")
        configure_engine(engine)
        with engine.begin() as conn:
            run_migrations(conn, IMPORT_REVISION)
        with closing(sqlite3.connect(snapshot)) as source_db, engine.begin() as conn:
            source_db.row_factory = sqlite3.Row
            conn.exec_driver_sql("PRAGMA defer_foreign_keys=ON")
            source_tables = {
                r[0]
                for r in source_db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                )
            }
            for table in Base.metadata.sorted_tables:
                if table.name not in source_tables:
                    continue
                columns = set(_columns(source_db, table.name))
                target_columns = set(_columns(conn, table.name))
                ignored[table.name] = sorted(columns - target_columns)
                copied[table.name] = _copy_table(source_db, conn, table, columns, target_columns)
            if _CONVERSION_CACHE in source_tables:
                # The native pickers read this saved table, including its row
                # order, text factors, stale names, global rows, and empty state.
                # Revision 0021 builds the table only when it is absent, so the
                # saved rows replace the rebuild.
                conn.exec_driver_sql(SCHEMA["ddl"][_CONVERSION_CACHE])
                columns = _columns(conn, _CONVERSION_CACHE)
                fields = ",".join(f'"{name}"' for name in columns)
                records = source_db.execute(
                    f'SELECT {fields} FROM "{_CONVERSION_CACHE}" ORDER BY rowid'
                ).fetchall()
                if records:
                    placeholders = ",".join("?" for _ in columns)
                    conn.exec_driver_sql(
                        f'INSERT INTO "{_CONVERSION_CACHE}" ({fields}) VALUES ({placeholders})',
                        [tuple(row) for row in records],
                    )
                copied[_CONVERSION_CACHE] = len(records)
            if "api_keys" in source_tables:
                project_models.record_imported_api_keys(
                    conn, source_db.execute("SELECT id,api_key FROM api_keys")
                )
            if "migrations" in source_tables:
                conn.exec_driver_sql(SCHEMA["ddl"]["migrations"])
                history = source_db.execute(
                    "SELECT migration,execution_time_timestamp FROM migrations"
                ).fetchall()
                for row in history:
                    conn.exec_driver_sql(
                        "INSERT INTO migrations(migration,execution_time_timestamp) VALUES (?,?)",
                        tuple(row),
                    )
                copied["migrations"] = len(history)
            if source_db.execute(
                "SELECT 1 FROM sqlite_master WHERE name='sqlite_sequence'"
            ).fetchone():
                counters = {
                    table.name
                    for table in Base.metadata.tables.values()
                    if table.dialect_options["sqlite"]["autoincrement"]
                } | {_CONVERSION_CACHE}
                for sequence in source_db.execute("SELECT name, seq FROM sqlite_sequence"):
                    if sequence[0] not in counters:
                        continue
                    # Keep allocation history, including counters above all remaining row IDs.
                    conn.exec_driver_sql(
                        "UPDATE sqlite_sequence SET seq=MAX(seq, ?) WHERE name=?",
                        (sequence[1], sequence[0]),
                    )
                    conn.exec_driver_sql(
                        "INSERT INTO sqlite_sequence (name, seq) SELECT ?, ? "
                        "WHERE NOT EXISTS (SELECT 1 FROM sqlite_sequence WHERE name=?)",
                        (sequence[0], sequence[1], sequence[0]),
                    )
            if "user_permissions" not in source_tables:
                project_models.grant_admin_to_users_without_permissions(conn)
            if conn.exec_driver_sql("PRAGMA foreign_key_check").fetchone():
                raise ValueError("Imported database has invalid references")
        engine.dispose()
        engine = None
        # Hard link publishes a complete file without replacing an existing destination.
        os.link(temporary, target)
        return {
            "database": str(target),
            "source_snapshot": str(snapshot),
            "copied_tables": copied,
            "archived_columns": {k: v for k, v in ignored.items() if v},
            "archived_tables": sorted(source_tables - set(copied)),
        }
    except Exception:
        if snapshot_created:
            snapshot.unlink(missing_ok=True)
        raise
    finally:
        if engine:
            engine.dispose()
        Path(temporary).unlink(missing_ok=True)
