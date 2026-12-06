"""Purchase history used when the last-purchase cache has no row."""

from datetime import date
from decimal import Decimal

from grocy.db.models.stock import StockLog
from grocy.domains.stock.types import ORIGIN_TYPES, TransactionType


class StockHistory:
    def __init__(self, logs: list[StockLog]) -> None:
        edits: dict[str, StockLog] = {}
        for log in logs:
            if log.transaction_type == TransactionType.STOCK_EDIT_NEW:
                edits[log.stock_id] = log
        purchases = []
        for log in logs:
            if log.undone:
                continue
            origin = log.transaction_type in ORIGIN_TYPES and log.stock_id not in edits
            edit = log.transaction_type == TransactionType.STOCK_EDIT_NEW
            if origin or (edit and edits[log.stock_id].id == log.id):
                purchases.append(log)
        self.priced = sorted(
            (log for log in purchases if log.price and log.price > 0 and log.amount > 0),
            key=lambda log: (log.purchased_date or date.min, -log.id),
            reverse=True,
        )
        self.last = max(
            purchases,
            key=lambda log: (log.purchased_date or date.min, log.id),
            default=None,
        )

    @property
    def last_price(self) -> Decimal | None:
        if self.priced:
            return self.priced[0].price
        return Decimal("0") if self.last else None
