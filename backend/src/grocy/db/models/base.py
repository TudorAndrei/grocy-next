from datetime import datetime

from sqlalchemy import text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from grocy.db.native_columns import native_datetime


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    row_created_timestamp: Mapped[datetime | None] = mapped_column(
        native_datetime(),
        server_default=text("datetime('now', 'localtime')"),
        nullable=True,
    )
