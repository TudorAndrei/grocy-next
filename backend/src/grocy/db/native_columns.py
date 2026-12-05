"""Native SQLite defaults and nullability, independent of ORM insert defaults."""

from sqlalchemy import DateTime, DefaultClause, MetaData, Numeric, text
from sqlalchemy.dialects.sqlite import DATETIME
from sqlalchemy.ext.compiler import compiles

from grocy.db.migrations.pinned.grocy_4_5_0 import column_rules, storage_affinity


class NativeNumeric(Numeric):
    """Keep Decimal codecs while SQLite uses the native storage declaration."""

    def __init__(
        self,
        native_type: str = "NUMERIC",
        precision: int | None = None,
        scale: int | None = None,
        decimal_return_scale: int | None = None,
        asdecimal: bool = True,
    ) -> None:
        self.native_type = native_type
        super().__init__(precision, scale, decimal_return_scale, asdecimal)


@compiles(NativeNumeric, "sqlite")
def _native_numeric_sql(column_type: NativeNumeric, _compiler, **_kwargs) -> str:
    return column_type.native_type


def configure_native_columns(metadata: MetaData) -> None:
    for name, columns in column_rules().items():
        table = metadata.tables.get(name)
        if table is None:
            continue
        for name, rule in columns.items():
            if name not in table.columns:
                continue
            column = table.columns[name]
            column.nullable = rule["nullable"]
            default = rule["default"]
            column.server_default = DefaultClause(text(default)) if default is not None else None
            native_type = rule.get("type")
            if native_type is not None and isinstance(column.type, DateTime):
                column.type = column.type.with_variant(
                    DATETIME(truncate_microseconds=True), "sqlite"
                )
            if (
                native_type is not None
                and isinstance(column.type, Numeric)
                and storage_affinity(str(column.type)) != storage_affinity(native_type)
            ):
                previous = column.type
                column.type = NativeNumeric(
                    native_type,
                    previous.precision,
                    previous.scale,
                    previous.decimal_return_scale,
                    previous.asdecimal,
                )
