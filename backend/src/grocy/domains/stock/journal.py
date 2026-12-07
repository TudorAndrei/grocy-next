"""Rows and filter choices from the pinned stock journal view."""

from collections.abc import Awaitable
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from grocy.compatibility.php import filter_int
from grocy.db import rows as db
from grocy.domains.custom_data import service as custom_data
from grocy.domains.products import lookups
from grocy.domains.stock.types import TransactionType

TRANSACTION_TYPES = sorted(
    kind.value for kind in TransactionType if kind is not TransactionType.LEGACY_TRANSFER
)


class JournalChoice(BaseModel):
    id: int
    name: str | None


async def _choices(rows: Awaitable[list[dict[str, Any]]]) -> list[JournalChoice]:
    return [JournalChoice(**row) for row in await rows]


async def _users(session: AsyncSession) -> list[dict[str, Any]]:
    return await db.rows(session, "SELECT id,display_name AS name FROM users_dto")


class JournalRow(BaseModel):
    id: int
    product_id: int
    product_name: str | None
    amount: float
    qu_name: str | None
    qu_name_plural: str | None
    row_created_timestamp: str | None
    transaction_type: str | None
    location_id: int
    location_name: str | None
    user_display_name: str | None
    note: str | None
    stock_id: str
    spoiled: int
    undone: int
    undone_timestamp: str | None
    correlation_id: str | None
    custom_values: dict[str, str | None] = Field(default_factory=dict)


class JournalView(BaseModel):
    rows: list[JournalRow]
    products: list[JournalChoice]
    locations: list[JournalChoice]
    users: list[JournalChoice]
    transaction_types: list[str]


class JournalSummaryRow(BaseModel):
    product_id: int
    product_name: str | None
    transaction_type: str | None
    user_id: int
    user_display_name: str | None
    qu_name: str | None
    qu_name_plural: str | None
    amount: float


class JournalSummaryView(BaseModel):
    rows: list[JournalSummaryRow]
    products: list[JournalChoice]
    users: list[JournalChoice]
    transaction_types: list[str]


async def journal_summary(
    session: AsyncSession,
    product_id: str | None,
    user_id: str | None,
    transaction_type: str | None,
) -> JournalSummaryView:
    parameters = {
        key: value
        for key, value in {
            "product_id": product_id,
            "user_id": user_id,
            "transaction_type": transaction_type,
        }.items()
        if value is not None
    }
    # Unlike the journal window, these native controller limits use the
    # original query text with SQLite equality, including empty values.
    where = " AND ".join(f"{key}=:{key}" for key in parameters)
    result = await session.execute(
        text("SELECT * FROM uihelper_stock_journal_summary" + (f" WHERE {where}" if where else "")),
        parameters,
    )
    rows = [JournalSummaryRow(**row) for row in result.mappings()]
    return JournalSummaryView(
        rows=rows,
        products=await _choices(lookups.active_choices(session, "products")),
        users=await _choices(_users(session)),
        transaction_types=TRANSACTION_TYPES,
    )


async def journal_view(
    session: AsyncSession, product: str | None, months: str | None
) -> JournalView:
    # The native controller validates the number, then keeps the original text
    # in SQLite's date modifier (including signs and surrounding whitespace).
    span = months if months is not None and filter_int(months) is not None else "6"
    identity = filter_int(product) if product is not None else None
    parameters: dict[str, str | int] = {"span": f"-{span} months"}
    where = "row_created_timestamp > DATE(DATE('now','localtime'),:span)"
    if identity is not None:
        where += " AND product_id=:product"
        parameters["product"] = identity
    result = await session.execute(
        text(
            f"SELECT * FROM uihelper_stock_journal WHERE {where} "
            "ORDER BY row_created_timestamp DESC"
        ),
        parameters,
    )
    rows = [JournalRow(**row) for row in result.mappings()]
    values = await custom_data.values_by_object(session, "stock")
    for row in rows:
        row.custom_values = values.saved(row.stock_id)

    return JournalView(
        rows=rows,
        products=await _choices(lookups.active_choices(session, "products")),
        locations=await _choices(
            db.rows(session, "SELECT id,name FROM locations ORDER BY name COLLATE NOCASE")
        ),
        users=await _choices(_users(session)),
        transaction_types=TRANSACTION_TYPES,
    )
