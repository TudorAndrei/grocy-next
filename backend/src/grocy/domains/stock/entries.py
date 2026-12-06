"""Stock entry rows and active lookup lists used by the legacy page."""

from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from grocy.core.errors import NotFoundError
from grocy.db import rows as db
from grocy.domains.custom_data import service as custom_data
from grocy.domains.stock.journal import JournalChoice


class EntryRow(BaseModel):
    id: int
    product_id: int
    stock_id: str
    amount: float
    best_before_date: str | None
    purchased_date: str | None
    row_created_timestamp: str | None
    price: float | None
    open: int
    location_id: int
    shopping_location_id: int | None
    note: str | None
    qu_factor_price_to_stock: float
    qu_factor_purchase_to_stock: float
    product_name: str | None
    qu_name: str | None
    qu_name_plural: str | None
    price_qu_name: str | None
    purchase_qu_name: str | None
    location_name: str | None
    shopping_location_name: str | None
    enable_tare_weight_handling: int | None
    disable_open: int | None
    due_type: int | None
    product_values: dict[str, str | None] = Field(default_factory=dict)
    stock_values: dict[str, str | None] = Field(default_factory=dict)


class EntriesView(BaseModel):
    rows: list[EntryRow]
    products: list[JournalChoice]
    locations: list[JournalChoice]
    stores: list[JournalChoice]


async def stock_entry_row(session: AsyncSession, entry_id: str) -> dict[str, Any] | None:
    """The raw `stock` row; the id is bound as text like the Grocy controllers bind it."""
    return await db.row(session, "SELECT * FROM `stock` WHERE `id` = ?", (entry_id,))


async def entry_editor(session: AsyncSession, entry_id: int | str) -> dict:
    # StockEntryEditForm passes its route argument straight to LessQL/PDO. Keep
    # raw aliases such as "02" and "2e0" for SQLite's column-affinity comparison;
    # the typed modern route still supplies an int.
    result = await session.execute(
        text(
            "SELECT s.*,p.name AS product_name,q.name AS qu_name FROM stock s "
            "JOIN products p ON p.id=s.product_id "
            "LEFT JOIN quantity_units q ON q.id=p.qu_id_stock WHERE s.id=:id"
        ),
        {"id": entry_id},
    )
    entry = result.mappings().first()
    if entry is None:
        raise NotFoundError(f"Stock entry {entry_id} not found")

    async def rows(sql: str) -> list[dict]:
        result = await session.execute(text(sql))
        return [dict(row) for row in result.mappings()]

    return {
        "entry": dict(entry),
        "locations": await rows(
            "SELECT id,name FROM locations WHERE active=1 ORDER BY name COLLATE NOCASE"
        ),
        "stores": await rows(
            "SELECT id,name FROM shopping_locations WHERE active=1 ORDER BY name COLLATE NOCASE"
        ),
        "fields": await custom_data.fields(session, "stock", columns=custom_data.EDITOR_COLUMNS),
        "values": await custom_data.values(session, "stock", entry["stock_id"]),
    }


async def entries_view(session: AsyncSession) -> EntriesView:
    # The template resolves display names against active lists. An inactive
    # reference keeps its stock row but has no display name or filter choice.
    result = await session.execute(
        text(
            "SELECT e.id,e.product_id,e.stock_id,e.amount,e.best_before_date,e.purchased_date,"
            "e.row_created_timestamp,e.price,e.open,e.location_id,e.shopping_location_id,"
            "e.note,e.qu_factor_price_to_stock,e.qu_factor_purchase_to_stock,"
            "p.name AS product_name,p.enable_tare_weight_handling,"
            "p.disable_open,p.due_type,q.name AS qu_name,q.name_plural AS qu_name_plural,"
            "pq.name AS price_qu_name,bq.name AS purchase_qu_name,l.name AS location_name,"
            "sl.name AS shopping_location_name FROM uihelper_stock_entries e "
            "LEFT JOIN products p ON p.id=e.product_id AND p.active=1 "
            "LEFT JOIN quantity_units q ON q.id=p.qu_id_stock AND q.active=1 "
            "LEFT JOIN quantity_units pq ON pq.id=p.qu_id_price AND pq.active=1 "
            "LEFT JOIN quantity_units bq ON bq.id=p.qu_id_purchase AND bq.active=1 "
            "LEFT JOIN locations l ON l.id=e.location_id AND l.active=1 "
            "LEFT JOIN shopping_locations sl ON sl.id=e.shopping_location_id AND sl.active=1 "
            "ORDER BY e.product_id"
        )
    )
    rows = [EntryRow(**row) for row in result.mappings()]
    product_values = await custom_data.values_by_object(session, "products")
    stock_values = await custom_data.values_by_object(session, "stock")
    for row in rows:
        row.product_values = product_values.saved(row.product_id)
        row.stock_values = stock_values.saved(row.stock_id)

    async def choices(table: str) -> list[JournalChoice]:
        result = await session.execute(
            text(f"SELECT id,name FROM {table} WHERE active=1 ORDER BY name COLLATE NOCASE")
        )
        return [JournalChoice(**row) for row in result.mappings()]

    return EntriesView(
        rows=rows,
        products=await choices("products"),
        locations=await choices("locations"),
        stores=await choices("shopping_locations"),
    )
