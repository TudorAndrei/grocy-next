"""Grocy's CompactStockEntries: merge stock entries that differ only in their stock ID."""

import json
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from grocy.db.models.settings import UserfieldDefinition, UserfieldValue
from grocy.db.models.stock import StockEntry, StockLog


async def compact_entries(session: AsyncSession, product_id: int) -> None:
    await session.flush()
    entries = list(
        (
            await session.scalars(
                select(StockEntry)
                .where(StockEntry.product_id == product_id)
                .order_by(StockEntry.id)
            )
        ).all()
    )
    protected = set(
        (
            await session.scalars(
                select(UserfieldValue.object_id).where(
                    UserfieldValue.field_id.in_(
                        select(UserfieldDefinition.id).where(UserfieldDefinition.entity == "stock")
                    ),
                    UserfieldValue.value.is_not(None),
                    UserfieldValue.value != "",
                )
            )
        ).all()
    )
    groups: dict[tuple, list[StockEntry]] = {}
    for entry in entries:
        if entry.stock_id.startswith("x") or entry.stock_id in protected:
            continue
        key = (
            entry.best_before_date,
            entry.purchased_date,
            entry.price,
            entry.open,
            entry.opened_date,
            entry.location_id,
            entry.shopping_location_id,
            entry.note or "",
        )
        groups.setdefault(key, []).append(entry)
    for group in groups.values():
        if len(group) < 2:
            continue
        keep = group[-1]
        stock_id = min(entry.stock_id for entry in group)
        old_stock_ids = {entry.stock_id for entry in group}
        keep.stock_id = stock_id
        keep.amount = sum((entry.amount for entry in group), Decimal("0"))
        # Native compaction also renames split rows at other locations.
        # Their transfer bookings must still resolve to the saved stock ID.
        for entry in entries:
            if entry.stock_id in old_stock_ids:
                entry.stock_id = stock_id
        logs = (
            await session.scalars(select(StockLog).where(StockLog.product_id == product_id))
        ).all()
        for log in logs:
            if log.stock_id in old_stock_ids:
                log.stock_id = stock_id
            if not log.undo_data:
                continue
            data = json.loads(log.undo_data)
            for name in ("before", "after"):
                snapshot = data.get(name)
                if snapshot and snapshot.get("stock_id") in old_stock_ids:
                    snapshot["stock_id"] = stock_id
                    snapshot["id"] = keep.id
            if data.get("split_stock_id") in old_stock_ids:
                data["split_stock_id"] = stock_id
            log.undo_data = json.dumps(data)
        for entry in group[:-1]:
            await session.delete(entry)
    await session.flush()
