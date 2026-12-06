"""Response shapes shared by the web-client extension routes under /api/v2.

The models describe what the services already return. A model without extra keys
drops nothing, because the routes list every key they send. A model that allows
extra keys mirrors a database table or compatibility view whose full column set
belongs to the pinned Grocy schema; its listed fields are the ones the client reads.
"""

from typing import Any

from pydantic import BaseModel, ConfigDict

# SQLite returns the stored type of a column, so a value can be a number or text.
SqlValue = str | int | float | bool | None
# Values of user-defined fields, keyed by field name.
FieldValues = dict[str, Any]
# The user-defined field values that a row carries, keyed by field name.
CustomValues = dict[str, SqlValue]


class Row(BaseModel):
    """A table or view row; extra columns pass through unchanged."""

    model_config = ConfigDict(extra="allow")


class IdName(BaseModel):
    id: int
    name: str


class QuantityUnit(BaseModel):
    id: int
    name: str
    name_plural: str | None
    plural_forms: str | None


class ProductChoice(BaseModel):
    id: int
    name: str
    qu_id_stock: int
    qu_id_purchase: int


class LocationChoice(BaseModel):
    id: int
    name: str
    is_freezer: int


class ProductBarcodes(BaseModel):
    product_id: int
    barcodes: str | None


class UnitConversion(BaseModel):
    product_id: int | None
    from_qu_id: int | None
    to_qu_id: int | None
    factor: SqlValue
    to_qu_name: str | None
    to_qu_name_plural: str | None


class FieldDefinition(BaseModel):
    id: int
    name: str
    caption: str
    type: str
    input_required: SqlValue
    default_value: SqlValue
    config: SqlValue


class UserField(Row):
    """A `userfields` row."""

    id: int
    name: str
    caption: str
    type: str
    entity: str


class UserFieldValue(BaseModel):
    object_id: SqlValue
    name: str
    value: SqlValue


class UserChoice(BaseModel):
    id: int
    username: str
    display_name: str


class StockBooking(Row):
    """A `stock_log` booking; the serialized columns follow the table."""

    id: int
    product_id: int
    transaction_type: str
    transaction_id: str | None


class ProductRow(Row):
    """A `products` row."""

    id: int
    name: str


class QuantityUnitRow(Row):
    """A `quantity_units` row."""

    id: int
    name: str


class RecipeRow(Row):
    """A `recipes` row."""

    id: int
    name: str
    type: str


class ConversionRow(Row):
    """A `cache__quantity_unit_conversions_resolved` row."""

    product_id: int | None
    from_qu_id: int | None
    to_qu_id: int | None
    factor: SqlValue


class BarcodeRow(Row):
    """A `product_barcodes_comma_separated` row."""

    product_id: int
    barcodes: str | None


class MealPlanSectionRow(Row):
    """A `meal_plan_sections` row."""

    id: int
    # SQLite keeps the stored type, so an imported section can hold text or null here.
    name: SqlValue
    sort_number: SqlValue
    time_info: SqlValue
    time_hms: SqlValue


class NamedRow(Row):
    """A row of a table with an `id` and a `name`."""

    id: int
    name: str


class UserRow(Row):
    """A `users_dto` row."""

    id: int
    username: str
    display_name: str
