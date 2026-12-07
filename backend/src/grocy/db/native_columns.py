"""Column types that keep the pinned native SQLite storage declarations."""

from sqlalchemy import DateTime, Numeric
from sqlalchemy.dialects.sqlite import DATETIME
from sqlalchemy.ext.compiler import compiles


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


def native_datetime() -> DateTime:
    """A native DATETIME column; SQLite stores whole seconds, as Grocy does."""
    return DateTime(timezone=False).with_variant(DATETIME(truncate_microseconds=True), "sqlite")
