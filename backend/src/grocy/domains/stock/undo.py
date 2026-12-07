"""Undo stock bookings and whole transactions (Grocy's UndoBooking and UndoTransaction)."""

import json
import uuid
from collections.abc import Iterable
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from grocy.core.errors import GrocyError
from grocy.core.time import server_now
from grocy.db.dates import parse_date
from grocy.db.models.stock import StockEntry, StockLog
from grocy.domains.products.service import ProductsService
from grocy.domains.stock.types import TransactionType


async def undo_booking(session: AsyncSession, booking_id: int) -> dict:
    log = await session.get(StockLog, booking_id)
    if log is None:
        raise GrocyError(f"Booking {booking_id} not found")
    if log.undone:
        raise GrocyError("booking already undone", code="already_undone")
    related = (
        (
            await session.execute(
                select(StockLog)
                .where(
                    StockLog.correlation_id == log.correlation_id
                    if log.correlation_id
                    else StockLog.id == log.id,
                    StockLog.undone == 0,
                )
                .order_by(StockLog.id.desc())
            )
        )
        .scalars()
        .all()
    )
    if not related:
        related = [log]
    for item in related:
        await _undo_single(session, item)
    return {
        "id": booking_id,
        "undone": True,
        "transaction_id": log.transaction_id,
        "transaction_type": log.transaction_type,
    }


async def undo_transaction(session: AsyncSession, transaction_id: str) -> dict:
    stmt = select(StockLog).where(
        StockLog.transaction_id == transaction_id,
        StockLog.undone == 0,
    )
    logs = (await session.execute(stmt.order_by(StockLog.id.desc()))).scalars().all()
    if not logs:
        raise GrocyError(f"Transaction {transaction_id} not found")
    for log in logs:
        await _undo_single(session, log)
    return {
        "transaction_id": transaction_id,
        "undone": True,
        "bookings_undone": len(logs),
    }


async def _undo_single(session: AsyncSession, log: StockLog) -> None:
    # SQLite REAL history must keep amounts below the ORM's six-decimal scale.
    saved_amount = await session.scalar(
        text("SELECT amount FROM stock_log WHERE id=:id"), {"id": log.id}
    )
    amount = Decimal(str(saved_amount))
    snapshot = _legacy_snapshot(log)
    subsequent = await session.scalar(
        select(StockLog.id)
        .where(
            StockLog.stock_id == log.stock_id,
            StockLog.id > log.id,
            StockLog.undone == 0,
            StockLog.correlation_id.is_not(None),
        )
        .limit(1)
    )
    if subsequent is not None:
        raise GrocyError("Undo later stock changes first", code="dependent_booking")
    if log.transaction_type in {TransactionType.STOCK_EDIT_NEW, TransactionType.STOCK_EDIT_OLD}:
        if log.transaction_type == TransactionType.STOCK_EDIT_OLD:
            entry = await session.get(StockEntry, log.stock_row_id)
            if entry is None:
                raise GrocyError("Stock entry no longer exists", code="dependent_booking")
            entry.amount = amount
            entry.price = log.price
            entry.best_before_date = log.best_before_date
            entry.purchased_date = log.purchased_date
            entry.location_id = log.location_id
            entry.opened_date = log.opened_date
            entry.open = int(log.opened_date is not None)
            entry.note = log.note
    # The type rules are Grocy's UndoBooking. A self-production booking also creates a
    # stock entry (ORIGIN_TYPES), but Grocy cannot undo it, so it falls to the last branch.
    elif log.transaction_type == TransactionType.PURCHASE or (
        log.transaction_type == TransactionType.INVENTORY_CORRECTION and amount > 0
    ):
        entries = (
            await session.scalars(select(StockEntry).where(StockEntry.stock_id == log.stock_id))
        ).all()
        # Grocy 4.5.0 removes the full compacted entry for this stock ID.
        for entry in entries:
            await session.delete(entry)
    elif (
        log.transaction_type in {TransactionType.CONSUME, TransactionType.INVENTORY_CORRECTION}
        and amount < 0
    ):
        session.add(
            StockEntry(
                product_id=log.product_id,
                amount=-amount,
                stock_id=log.stock_id,
                best_before_date=log.best_before_date,
                purchased_date=log.purchased_date,
                price=log.price,
                location_id=log.location_id,
                open=int(log.opened_date is not None),
                opened_date=log.opened_date,
                note=log.note,
            )
        )
    elif log.transaction_type == TransactionType.PRODUCT_OPENED:
        entry = await session.scalar(
            select(StockEntry)
            .where(
                StockEntry.stock_id == log.stock_id,
                StockEntry.amount == amount,
                StockEntry.purchased_date == log.purchased_date,
            )
            .order_by(StockEntry.id)
            .limit(1)
        )
        if entry is not None:
            entry.open = 0
            entry.opened_date = None
            entry.best_before_date = log.best_before_date
    elif log.transaction_type == TransactionType.TRANSFER_TO:
        entry = await session.scalar(
            select(StockEntry)
            .where(
                StockEntry.stock_id == log.stock_id,
                StockEntry.location_id == log.location_id,
            )
            .order_by(StockEntry.id)
            .limit(1)
        )
        if entry is None:
            raise GrocyError("Stock entry no longer exists", code="dependent_booking")
        entry.amount -= amount
        if entry.amount == 0:
            await session.delete(entry)
    elif log.transaction_type == TransactionType.TRANSFER_FROM:
        entry = await session.scalar(
            select(StockEntry)
            .where(
                StockEntry.stock_id == log.stock_id,
                StockEntry.location_id == log.location_id,
            )
            .order_by(StockEntry.id)
            .limit(1)
        )
        if entry is not None:
            entry.amount -= amount
        else:
            product = await ProductsService(session).get(log.product_id)
            session.add(
                StockEntry(
                    product_id=log.product_id,
                    amount=-amount,
                    stock_id=log.stock_id,
                    best_before_date=log.best_before_date,
                    purchased_date=log.purchased_date,
                    price=log.price,
                    location_id=product.location_id,
                    opened_date=log.opened_date,
                    note=log.note,
                )
            )
    elif log.transaction_type == TransactionType.LEGACY_TRANSFER:
        entry = await session.get(StockEntry, log.stock_row_id)
        if entry is None or entry.amount < abs(amount):
            raise GrocyError("Undo later stock changes first", code="dependent_booking")
        entry.amount -= abs(amount)
        if entry.amount == 0:
            await session.delete(entry)
        if not snapshot:
            # Those releases kept the source location only in the note, as "from:<id>".
            snapshot = {"location_id": int((log.note or "from:0").split(":", 1)[1])}
        await _restore_amount(session, log, snapshot, abs(amount))
    else:
        raise GrocyError("This booking cannot be undone")
    log.undone = 1
    log.undone_timestamp = server_now()
    await session.flush()


def _legacy_snapshot(log: StockLog) -> dict[str, Any]:
    """The source entry that a legacy transfer booking saved in undo_data, as {"before": ...}.

    Current bookings do not write undo_data; they are undone from their own columns.
    """
    return json.loads(log.undo_data).get("before") or {} if log.undo_data else {}


def rename_legacy_snapshots(
    logs: Iterable[StockLog], old_stock_ids: set[str], stock_id: str, entry_id: int
) -> None:
    """Keep legacy transfer undo snapshots on the entry that compaction keeps."""
    for log in logs:
        snapshot = _legacy_snapshot(log)
        if snapshot.get("stock_id") in old_stock_ids:
            snapshot.update(stock_id=stock_id, id=entry_id)
            log.undo_data = json.dumps({**json.loads(log.undo_data or "{}"), "before": snapshot})


async def _restore_amount(
    session: AsyncSession, log: StockLog, snapshot: dict, amount: Decimal
) -> None:
    stock_id = snapshot.get("stock_id") or log.stock_id or uuid.uuid4().hex
    location_id = snapshot.get("location_id", log.location_id)
    entry = await session.scalar(
        select(StockEntry)
        .where(
            StockEntry.stock_id == stock_id,
            StockEntry.location_id == location_id,
        )
        .order_by(StockEntry.id)
    )
    if entry is not None:
        entry.amount += amount
        return
    opened = snapshot.get("opened_date")
    session.add(
        StockEntry(
            product_id=log.product_id,
            amount=amount,
            best_before_date=log.best_before_date,
            purchased_date=log.purchased_date,
            stock_id=stock_id,
            price=log.price,
            location_id=snapshot.get("location_id", log.location_id),
            open=snapshot.get("open", 0),
            opened_date=(
                parse_date(opened) if len(opened) == 10 else datetime.fromisoformat(opened)
            )
            if opened
            else None,
            shopping_location_id=snapshot.get("shopping_location_id"),
            note=snapshot.get("note"),
        )
    )
