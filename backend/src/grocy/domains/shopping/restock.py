"""Stock bookings that lower stock, followed by Grocy's shopping list auto-add.

Grocy adds the products below their minimum stock amount to the user's shopping list
after a consume, an open, or an inventory that lowers the stock. With
save_each_write, the booking is saved first, so a failing auto-add (for example a
missing shopping list) keeps the booking, as in Grocy.
"""

from decimal import Decimal
from typing import Any

from grocy.core.actor import Actor
from grocy.db import rows as db
from grocy.domains.shopping.service import ShoppingService
from grocy.domains.stock.bookings import StockBookings


async def after_reduction(bookings: StockBookings, actor: Actor) -> None:
    """The auto-add after one or more bookings that lowered stock."""
    if bookings.save_each_write:
        await bookings.session.commit()
    await ShoppingService(bookings.session).auto_add_missing(actor.user_id)


async def consume(
    bookings: StockBookings, actor: Actor, product_id: int, amount: Decimal | float, **options: Any
) -> str:
    transaction_id = await bookings.consume(actor, product_id, amount, **options)
    await after_reduction(bookings, actor)
    return transaction_id


async def open_product(
    bookings: StockBookings, actor: Actor, product_id: int, amount: Decimal, **options: Any
) -> str:
    transaction_id = await bookings.open(actor, product_id, amount, **options)
    await after_reduction(bookings, actor)
    return transaction_id


async def inventory(
    bookings: StockBookings, actor: Actor, product_id: int, new_amount: Decimal, **options: Any
) -> tuple[str, bool]:
    """The transaction ID, and whether the count lowered the stock."""
    transaction_id = await bookings.inventory(actor, product_id, new_amount, **options)
    first = await db.value(
        bookings.session,
        "SELECT amount FROM stock_log WHERE transaction_id=:id ORDER BY id LIMIT 1",
        {"id": transaction_id},
    )
    lowered = first is not None and Decimal(str(first)) < 0
    if lowered:
        await after_reduction(bookings, actor)
    return transaction_id, lowered
