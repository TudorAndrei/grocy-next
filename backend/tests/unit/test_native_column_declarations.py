"""The model declarations match the pinned Grocy 4.5.0 column rules."""

from datetime import datetime

from sqlalchemy import DateTime, Numeric
from sqlalchemy.dialects import sqlite
from sqlalchemy.sql.elements import TextClause

from grocy.db.migrations.pinned.grocy_4_5_0 import column_rules, storage_affinity
from grocy.db.models import Base


def _differences() -> list[str]:
    differences = []
    for table_name, rules in column_rules().items():
        table = Base.metadata.tables.get(table_name)
        if table is None:
            continue
        for name, rule in rules.items():
            if name not in table.columns:
                continue
            column = table.columns[name]
            key = f"{table_name}.{name}"
            if column.nullable != rule["nullable"]:
                differences.append(f"{key}: nullable {column.nullable}")
            default = column.server_default
            declared = (
                default.arg.text
                if default is not None and isinstance(default.arg, TextClause)
                else default
            )
            if declared != rule["default"]:
                differences.append(f"{key}: server default {declared!r}")
            native = rule.get("type")
            if native is None:
                continue
            if isinstance(column.type, DateTime):
                variant = column.type._variant_mapping.get("sqlite")
                stored = (
                    variant.bind_processor(sqlite.dialect())(datetime(2027, 1, 2, 3, 4, 5, 6))
                    if isinstance(variant, sqlite.DATETIME)
                    else None
                )
                if stored != "2027-01-02 03:04:05":
                    differences.append(f"{key}: no native DATETIME variant")
            if isinstance(column.type, Numeric):
                compiled = column.type.compile(dialect=sqlite.dialect())
                if storage_affinity(compiled) != storage_affinity(native):
                    differences.append(f"{key}: storage {compiled}")
    return differences


def test_models_declare_the_pinned_native_columns():
    assert _differences() == []
