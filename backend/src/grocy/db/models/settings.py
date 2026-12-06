from datetime import datetime

from sqlalchemy import ForeignKey, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from grocy.db.models.base import Base, TimestampMixin
from grocy.db.native_columns import native_datetime
from grocy.db.pinned_schema import native_checks


class UserSetting(Base, TimestampMixin):
    __tablename__ = "user_settings"
    __table_args__ = (
        UniqueConstraint("user_id", "key", name="uq_user_setting"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    key: Mapped[str] = mapped_column(String(255), nullable=False)
    value: Mapped[str | None] = mapped_column(Text)
    row_updated_timestamp: Mapped[datetime | None] = mapped_column(
        native_datetime(), server_default=text("datetime('now', 'localtime')")
    )


class UserfieldValue(Base, TimestampMixin):
    __tablename__ = "userfield_values"
    __table_args__ = (
        UniqueConstraint("field_id", "object_id", name="uq_userfield_value_identity"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    field_id: Mapped[int] = mapped_column(Integer, nullable=False)
    object_id: Mapped[str] = mapped_column(Text, nullable=False)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    # Keep the original keys as legacy metadata. Runtime identity uses field_id.
    entity: Mapped[str | None] = mapped_column(String(128))
    name: Mapped[str | None] = mapped_column(String(255))


class UserfieldDefinition(Base, TimestampMixin):
    __tablename__ = "userfields"
    __table_args__ = (
        *native_checks("userfields"),
        UniqueConstraint("entity", "name"),
        {"sqlite_autoincrement": True},
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entity: Mapped[str] = mapped_column(String(128), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    caption: Mapped[str] = mapped_column(String(255), nullable=False)
    type: Mapped[str] = mapped_column(String(64), nullable=False, default="text")
    input_required: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    default_value: Mapped[str | None] = mapped_column(Text)
    show_as_column_in_tables: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    config: Mapped[str | None] = mapped_column(Text)
    sort_number: Mapped[int] = mapped_column(Integer, nullable=True, default=0)


class UserEntity(Base, TimestampMixin):
    __tablename__ = "userentities"
    __table_args__ = ({"sqlite_autoincrement": True},)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    caption: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    show_in_sidebar_menu: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    icon_css_class: Mapped[str | None] = mapped_column(String(255))


class UserObject(Base, TimestampMixin):
    __tablename__ = "userobjects"
    __table_args__ = ({"sqlite_autoincrement": True},)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    userentity_id: Mapped[int] = mapped_column(ForeignKey("userentities.id"), nullable=False)
