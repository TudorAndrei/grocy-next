"""Stock entries and stock log rows: ordering, booking rows and their serialized form."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from grocy.core.actor import Actor
from grocy.core.errors import GrocyError
from grocy.db import rows as db
from grocy.db.models.catalog import Product
from grocy.db.models.stock import StockEntry, StockLog
from grocy.db.pinned_schema import SCHEMA
from grocy.db.types import database_time
from grocy.domains.products.service import ProductsService


def serialize_entry(row: StockEntry) -> dict:
    return {
        "id": row.id,
        "product_id": row.product_id,
        "amount": float(row.amount),
        "best_before_date": (row.best_before_date.isoformat() if row.best_before_date else None),
        "purchased_date": (row.purchased_date.isoformat() if row.purchased_date else None),
        "location_id": row.location_id,
        "shopping_location_id": row.shopping_location_id,
        "open": row.open,
        "opened_date": database_time(row.opened_date),
        "stock_id": row.stock_id,
        "price": float(row.price) if row.price is not None else None,
        "note": row.note,
        "row_created_timestamp": database_time(row.row_created_timestamp),
    }


def serialize_log(log: StockLog) -> dict:
    result = {}
    for column in log.__table__.columns:
        if column.name == "undo_data":
            continue
        value = getattr(log, column.name)
        if isinstance(value, Decimal):
            value = float(value)
        elif isinstance(value, datetime):
            value = value.isoformat(sep=" ", timespec="seconds")
        elif isinstance(value, date):
            value = value.isoformat()
        result[column.name] = value
    return result


async def ordered_entries(
    session: AsyncSession,
    product_id: int,
    *,
    location_id: int | None = None,
    include_sub_products: bool = False,
) -> list[StockEntry]:
    """Stock entries by the `priority` rank of Grocy's default consume rule (stock_next_use)."""
    ids = (
        await ProductsService(session).child_ids(product_id)
        if include_sub_products
        else [product_id]
    )
    stmt = select(StockEntry).join(Product).where(StockEntry.product_id.in_(ids))
    if location_id is not None:
        stmt = stmt.where(StockEntry.location_id == location_id)
    order = (
        case((Product.default_consume_location_id == StockEntry.location_id, 0), else_=1),
        StockEntry.open.desc(),
        StockEntry.best_before_date.asc(),
        StockEntry.purchased_date.asc(),
    )
    stmt = stmt.order_by(
        func.row_number().over(partition_by=StockEntry.product_id, order_by=order),
        StockEntry.open.desc(),
        StockEntry.best_before_date.asc(),
        StockEntry.purchased_date.asc(),
        StockEntry.id.asc(),
    )
    return list((await session.execute(stmt)).scalars().all())


async def add_log(
    session: AsyncSession,
    *,
    actor: Actor,
    product_id: int,
    amount: Decimal,
    transaction_type: str,
    stock_id: str,
    best_before_date: date | None = None,
    purchased_date: date | None = None,
    used_date: date | None = None,
    spoiled: int = 0,
    price: Decimal | None = None,
    location_id: int | None = None,
    stock_row_id: int | None = None,
    transaction_id: str | None = None,
    note: str | None = None,
    undo_data: str | None = None,
    shopping_location_id: int | None = None,
    recipe_id: int | None = None,
    correlation_id: str | None = None,
    opened_date: date | datetime | None = None,
) -> StockLog:
    log = StockLog(
        product_id=product_id,
        amount=amount,
        best_before_date=best_before_date,
        purchased_date=purchased_date,
        used_date=used_date,
        spoiled=spoiled,
        stock_id=stock_id,
        transaction_type=transaction_type,
        price=price,
        opened_date=opened_date,
        correlation_id=correlation_id,
        location_id=location_id,
        transaction_id=transaction_id or uuid.uuid4().hex,
        stock_row_id=stock_row_id,
        user_id=actor.user_id,
        note=note,
        undo_data=undo_data,
        shopping_location_id=shopping_location_id,
        recipe_id=recipe_id,
    )
    session.add(log)
    await session.flush()
    return log


async def log_entry(
    session: AsyncSession,
    entry: StockEntry,
    *,
    actor: Actor,
    transaction_type: str,
    **overrides: Any,
) -> StockLog:
    """A booking of a stock entry's current values, with `overrides` for the others."""
    fields: dict[str, Any] = {
        "product_id": entry.product_id,
        "amount": entry.amount,
        "stock_id": entry.stock_id,
        "best_before_date": entry.best_before_date,
        "purchased_date": entry.purchased_date,
        "price": entry.price,
        "opened_date": entry.opened_date,
        "location_id": entry.location_id,
        "shopping_location_id": entry.shopping_location_id,
        "note": entry.note,
    }
    return await add_log(
        session, actor=actor, transaction_type=transaction_type, **(fields | overrides)
    )


async def transaction(session: AsyncSession, transaction_id: str) -> list[dict]:
    """The bookings of one transaction in the v2 shape (StockBooking)."""
    stmt = select(StockLog).where(StockLog.transaction_id == transaction_id)
    logs = (await session.execute(stmt.order_by(StockLog.id))).scalars().all()
    if not logs:
        raise GrocyError(f"Transaction {transaction_id} not found")
    return [serialize_log(log) for log in logs]


async def transaction_rows(session: AsyncSession, transaction_id: str) -> list[dict]:
    """The raw `stock_log` rows of one transaction, as Grocy's API returns them."""
    columns = ",".join(SCHEMA["tables"]["stock_log"])
    found = await db.rows(
        session,
        f"SELECT {columns} FROM stock_log WHERE transaction_id=:id",
        {"id": transaction_id},
    )
    if not found:
        raise GrocyError("No transaction was found by the given transaction id", code=None)
    return found
