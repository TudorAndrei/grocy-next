"""Stock booking vocabulary shared by the booking engine, history, journal and recipes."""

from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Any

from grocy.core.config import get_settings
from grocy.core.errors import GrocyError
from grocy.core.time import server_today
from grocy.db.models.stock import StockEntry


class TransactionType(StrEnum):
    """The `stock_log.transaction_type` values of Grocy 4.5.0 (StockService constants)."""

    PURCHASE = "purchase"
    CONSUME = "consume"
    INVENTORY_CORRECTION = "inventory-correction"
    PRODUCT_OPENED = "product-opened"
    SELF_PRODUCTION = "self-production"
    STOCK_EDIT_NEW = "stock-edit-new"
    STOCK_EDIT_OLD = "stock-edit-old"
    TRANSFER_FROM = "transfer_from"
    TRANSFER_TO = "transfer_to"
    # Grocy Next releases before transfer_from/transfer_to wrote one row per transfer,
    # with the source location in the note as "from:<id>". No migration rewrites them.
    LEGACY_TRANSFER = "transfer"


# Bookings that create a stock entry, so they count as its purchase.
ORIGIN_TYPES = frozenset(
    {
        TransactionType.PURCHASE,
        TransactionType.INVENTORY_CORRECTION,
        TransactionType.SELF_PRODUCTION,
    }
)

# Grocy's due date for products that never expire; the frontend uses the same date.
NEVER_EXPIRES = date(2999, 12, 31)

# Grocy's `$specificStockEntryId` value for "use the default consume order".
DEFAULT_STOCK_ENTRY = "default"


def due_date_after(days: int) -> date:
    """Today plus `days`, where Grocy's -1 means that the product never expires."""
    return NEVER_EXPIRES if days == -1 else server_today() + timedelta(days=days)


def optional_decimal(value: Any) -> Decimal | None:
    """A float or text amount as a Decimal of its shortest text, or None."""
    return None if value is None else Decimal(str(value))


def freezing_enabled() -> bool:
    return get_settings().feature_enabled("STOCK_PRODUCT_FREEZING")


def specific_entry(stock_entry_id: str | None) -> str | None:
    """The requested stock ID, or None for the default consume order."""
    return None if not stock_entry_id or stock_entry_id == DEFAULT_STOCK_ENTRY else stock_entry_id


def selected_entries(entries: list[StockEntry], stock_entry_id: str | None) -> list[StockEntry]:
    """The entries with the requested stock ID, or all of them for the default order."""
    if (specific := specific_entry(stock_entry_id)) is None:
        return entries
    return [entry for entry in entries if entry.stock_id == specific]


def require_positive(amount: Decimal, label: str = "amount") -> None:
    if not amount.is_finite() or amount <= 0:
        raise GrocyError(f"{label} must be positive", code="invalid_amount")
