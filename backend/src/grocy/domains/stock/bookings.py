"""The stock booking engine: purchase, consume, open, transfer, inventory and entry edits.

Each booking flushes and returns its transaction ID; the caller commits. Grocy runs
these bookings without a database transaction, so a failing label webhook or a failing
follow-up booking keeps the writes before it. `save_each_write` reproduces
that for the Grocy API routes: the consume engine commits each statement, and the
other bookings commit before a label webhook or a follow-up booking.

A booking does not touch the shopping list. Grocy adds missing products to the
shopping list after a consume or open; domains/shopping/restock.py runs a booking with it.
"""

import json
import uuid
from datetime import date, timedelta
from decimal import ROUND_FLOOR, Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from grocy.compatibility.input import database_error
from grocy.compatibility.php import argument_error, loose_equals, pdo_parameter, php_round
from grocy.core.actor import Actor
from grocy.core.errors import GrocyError, NotFoundError
from grocy.core.php_values import truthy
from grocy.db import rows as db
from grocy.db.dates import parse_date
from grocy.db.models.catalog import Location
from grocy.db.models.stock import StockEntry
from grocy.domains.printing.labels import automatic_stock_labels_enabled, stock_label
from grocy.domains.products.service import ProductsService
from grocy.domains.stock.compaction import compact_entries
from grocy.domains.stock.reads import StockReads
from grocy.domains.stock.records import add_log, ordered_entries, serialize_entry, serialize_log
from grocy.domains.stock.types import (
    ORIGIN_TYPES,
    TransactionType,
    due_date_after,
    freezing_enabled,
    specific_entry,
)
from grocy.domains.system.service import SystemService
from grocy.domains.units.service import UnitsService

CONSUME_TYPES = frozenset({TransactionType.CONSUME, TransactionType.INVENTORY_CORRECTION})


def _label_type(value: Any) -> int:
    # Grocy prints per unit for 2, one label for 1, and treats every other value as 0.
    try:
        label_type = int(value)
    except (TypeError, ValueError):
        return 0
    return label_type if label_type in {1, 2} else 0


class StockBookings:
    def __init__(
        self,
        session: AsyncSession,
        *,
        locale: str | None = None,
        save_each_write: bool = False,
    ) -> None:
        self.session = session
        self.products = ProductsService(session)
        self.reads = StockReads(session)
        self.locale = locale
        self.save_each_write = save_each_write

    async def _before_side_effect(self) -> None:
        if self.save_each_write:
            await self.session.commit()

    async def _label_locale(self, actor: Actor) -> str:
        if self.locale is None:
            self.locale = await SystemService(self.session).locale(actor.user_id, "")
        return self.locale

    async def _active_location(self, location_id: int, message: str) -> Location:
        location = await self.session.get(Location, location_id)
        if location is None or not location.active:
            raise GrocyError(message)
        return location

    async def purchase(
        self,
        actor: Actor,
        product_id: int,
        amount: Decimal,
        *,
        best_before_date: date | None = None,
        purchased_date: date | None = None,
        price: Decimal | None = None,
        location_id: int | None = None,
        shopping_location_id: int | None = None,
        note: str | None = None,
        transaction_type: str = TransactionType.PURCHASE,
        exact_amount: bool = False,
        stock_label_type: Any = 0,
    ) -> str:
        if not amount.is_finite() or amount <= 0:
            raise GrocyError("amount must be positive", code="invalid_amount")
        product = await self.products.get_active(product_id)
        if transaction_type not in ORIGIN_TYPES:
            raise GrocyError("Invalid purchase transaction type")
        if product.enable_tare_weight_handling and not exact_amount:
            amount -= await self.products.stock_amount(product_id) + product.tare_weight
            if amount <= 0:
                raise GrocyError("Gross amount must exceed stock plus tare weight")
        if best_before_date is None:
            days = product.default_best_before_days
            if location_id is not None:
                location = await self._active_location(location_id, "Location does not exist")
                if (
                    freezing_enabled()
                    and location.is_freezer
                    and product.default_best_before_days_after_freezing >= -1
                ):
                    days = product.default_best_before_days_after_freezing
            best_before_date = due_date_after(days)
        if price is not None and (not price.is_finite() or price < 0):
            raise GrocyError("Price must be non-negative")
        if not product.active or product.no_own_stock:
            raise GrocyError("Product cannot have its own stock")
        label_type = _label_type(stock_label_type)
        label_details = (
            await self.reads.product_details(product_id)
            if label_type > 0 and automatic_stock_labels_enabled()
            else None
        )
        transaction_id = uuid.uuid4().hex
        remaining = amount.to_integral_value(rounding=ROUND_FLOOR) if label_type == 2 else amount
        if remaining == 0:
            raise GrocyError("No transaction was found for the given amount")
        while remaining > 0:
            portion = min(Decimal("1"), remaining) if label_type == 2 else remaining
            stock_id = ("x" if label_type == 2 else "") + uuid.uuid4().hex
            entry = StockEntry(
                product_id=product.id,
                amount=portion,
                best_before_date=best_before_date,
                purchased_date=purchased_date or date.today(),
                stock_id=stock_id,
                price=price,
                location_id=location_id or product.location_id,
                shopping_location_id=shopping_location_id,
                note=note,
            )
            self.session.add(entry)
            await self.session.flush()
            await add_log(
                self.session,
                actor=actor,
                product_id=product.id,
                amount=portion,
                transaction_type=transaction_type,
                stock_id=stock_id,
                best_before_date=best_before_date,
                purchased_date=purchased_date or date.today(),
                price=price,
                location_id=entry.location_id,
                shopping_location_id=entry.shopping_location_id,
                note=note,
                transaction_id=transaction_id,
            )
            if label_details is not None:
                # Grocy saves each entry before it prints its label, and compacts after.
                await self._before_side_effect()
                await stock_label(
                    product_id,
                    label_details,
                    {
                        key: value
                        for key, value in serialize_entry(entry).items()
                        if key not in {"open", "opened_date", "row_created_timestamp"}
                    },
                    best_before_date.isoformat(),
                    await self._label_locale(actor),
                )
            remaining -= portion
        await compact_entries(self.session, product_id)
        return transaction_id

    async def consume(
        self,
        actor: Actor,
        product_id: int,
        amount: Decimal | float,
        *,
        spoiled: bool = False,
        transaction_type: str = TransactionType.CONSUME,
        location_id: int | None = None,
        stock_entry_id: str | None = None,
        recipe_id: int | None = None,
        exact_amount: bool = False,
        allow_subproduct_substitution: bool = False,
        transaction_id: str | None = None,
        require_selected_stock: bool = False,
    ) -> str:
        """Grocy's StockService::ConsumeProduct, with its float arithmetic.

        Grocy checks the amount against the product's whole stock, so a location or a
        stock entry with less stock is used up without an error. `require_selected_stock`
        rejects that case instead (the v2 API and MCP rule).
        """
        await self.session.flush()
        product = await db.row(
            self.session, "SELECT * FROM products WHERE id=:id AND active=1", {"id": product_id}
        )
        if product is None:
            raise GrocyError("Product does not exist or is inactive", code=None)
        amount = float(amount)
        if amount <= 0:
            raise GrocyError("Amount can't be <= 0", code=None)
        if location_id is not None and not await db.row(
            self.session, "SELECT id FROM locations WHERE id=:id AND active=1", {"id": location_id}
        ):
            raise GrocyError("Location does not exist", code=None)
        current = await db.row(
            self.session, "SELECT * FROM stock_current WHERE product_id=:id", {"id": product_id}
        )
        own = float(current["amount"]) if current else 0.0
        total = float(current["amount_aggregated"]) if current else 0.0
        if product["enable_tare_weight_handling"] == 1:
            tare = float(product["tare_weight"])
            if exact_amount:
                amount = own + tare - amount
            if amount < tare:
                raise GrocyError(
                    "The amount cannot be lower than the defined tare weight", code=None
                )
            amount = abs(amount - own - tare)
        if not isinstance(transaction_type, str) or transaction_type not in CONSUME_TYPES:
            label = pdo_parameter(transaction_type) or ""
            raise GrocyError(
                f"Transaction type {label} is not valid (StockService.ConsumeProduct)",
                code=None,
            )
        condition = "product_id=:id"
        if allow_subproduct_substitution:
            condition = (
                "(product_id=:id OR product_id IN (SELECT sub_product_id "
                "FROM products_resolved WHERE parent_product_id=:id))"
            )
        specific = specific_entry(stock_entry_id)
        entries = [
            row
            for row in await db.rows(
                self.session,
                f"SELECT * FROM stock_next_use WHERE {condition} AND open IN (0,1)",
                {"id": product_id},
            )
            if (location_id is None or loose_equals(row["location_id"], location_id))
            and (specific is None or loose_equals(row["stock_id"], specific))
        ]
        factors: dict[int, float] = {}
        units = UnitsService(self.session)
        for row in entries:
            if allow_subproduct_substitution and row["product_id"] != product_id:
                child = await db.row(
                    self.session,
                    "SELECT qu_id_stock FROM products WHERE id=:id",
                    {"id": row["product_id"]},
                )
                assert child is not None
                factor = await units.cached_factor(
                    row["product_id"], product["qu_id_stock"], child["qu_id_stock"]
                )
                if factor is not None:
                    factors[row["product_id"]] = float(factor)
        if require_selected_stock:
            selected = sum(
                float(row["amount"]) / factors.get(row["product_id"], 1.0) for row in entries
            )
            if php_round(selected, 2) < php_round(amount, 2):
                raise GrocyError(
                    f"insufficient stock: have {selected:g}, need {amount:g}",
                    code="insufficient_stock",
                )
        if php_round(amount, 2) > php_round(total, 2):
            raise GrocyError(
                "Amount to be consumed cannot be > current stock amount "
                "(if supplied, at the desired location)",
                code=None,
            )
        transaction_id = transaction_id or uuid.uuid4().hex
        for row in entries:
            if amount == 0:
                break
            conversion = factors.get(row["product_id"])
            if conversion is not None:
                amount *= conversion
            available = float(row["amount"])
            values = {
                key: row[key]
                for key in (
                    "product_id",
                    "best_before_date",
                    "purchased_date",
                    "stock_id",
                    "price",
                    "opened_date",
                    "location_id",
                    "note",
                )
            }
            values.update(
                amount=-min(amount, available),
                used_date=date.today().isoformat(),
                spoiled=spoiled,
                transaction_type=transaction_type,
                recipe_id=recipe_id,
                transaction_id=transaction_id,
                user_id=actor.user_id,
            )
            await self._write(
                f"INSERT INTO stock_log ({','.join(values)}) "
                f"VALUES ({','.join(':' + key for key in values)})",
                values,
            )
            if amount >= available:
                await self._write("DELETE FROM stock WHERE id=:id", {"id": row["id"]})
                amount -= available
                if conversion is not None:
                    amount /= conversion
            else:
                await self._write(
                    "UPDATE stock SET amount=:amount WHERE id=:id",
                    {"amount": available - amount, "id": row["id"]},
                )
                amount = 0
        for instance in list(self.session.identity_map.values()):
            if isinstance(instance, StockEntry):
                self.session.expire(instance)
        return transaction_id

    async def _write(self, statement: str, parameters: dict[str, Any]) -> None:
        """Bind values as PDO does: PHP strings, cut at the first NUL byte."""
        values = {}
        for key, value in parameters.items():
            parameter = pdo_parameter(int(value) if isinstance(value, bool) else value)
            values[key] = parameter.split("\x00", 1)[0] if parameter is not None else None
        try:
            await self.session.execute(text(statement), values)
        except DBAPIError as error:
            if self.save_each_write:
                await self.session.rollback()
            raise database_error(error) from error
        await self._before_side_effect()

    async def open(
        self,
        actor: Actor,
        product_id: int,
        amount: Decimal = Decimal("1"),
        *,
        stock_entry_id: str | None = None,
        allow_subproduct_substitution: bool = False,
    ) -> str:
        if not amount.is_finite() or amount <= 0:
            raise GrocyError("amount must be positive", code="invalid_amount")
        product = await self.products.get_active(product_id)
        if product.disable_open:
            raise GrocyError("Product cannot be opened")
        if product.enable_tare_weight_handling:
            raise GrocyError("Cannot open a tare weight product")
        details = await self.reads.product_details(product_id)
        available = Decimal(str(details["stock_amount_aggregated"])) - Decimal(
            str(details["stock_amount_opened_aggregated"])
        )
        if available < amount:
            raise GrocyError(
                f"insufficient unopened stock: have {available}, need {amount}",
                code="insufficient_stock",
            )
        remaining = amount
        entries = await ordered_entries(
            self.session, product_id, include_sub_products=allow_subproduct_substitution
        )
        if specific := specific_entry(stock_entry_id):
            entries = [entry for entry in entries if entry.stock_id == specific]
        closed = [e for e in entries if not e.open]
        units = UnitsService(self.session)
        factors = {}
        for entry in closed:
            child = await self.products.get(entry.product_id)
            factors[child.id] = await units.cached_factor_or_one(
                child.id, product.qu_id_stock, child.qu_id_stock
            )
        transaction_id = uuid.uuid4().hex
        for entry in closed:
            if remaining <= 0:
                break
            before = serialize_entry(entry)
            split_stock_id = None
            if allow_subproduct_substitution and entry.product_id != product_id:
                # PHP converts the remaining amount again for each child entry.
                remaining *= factors[entry.product_id]
            take = min(entry.amount, remaining)
            expiry = entry.best_before_date
            if product.default_best_before_days_after_open > 0:
                opened_expiry = date.today() + timedelta(
                    days=product.default_best_before_days_after_open
                )
                expiry = min(expiry, opened_expiry) if expiry else opened_expiry
            if (
                automatic_stock_labels_enabled()
                and product.auto_reprint_stock_label == 1
                and expiry != entry.best_before_date
            ):
                await self._before_side_effect()
                await stock_label(
                    product_id,
                    details,
                    await self.reads.label_entry(entry),
                    expiry.isoformat() if expiry else None,
                    await self._label_locale(actor),
                )
            if take < entry.amount:
                new_entry = StockEntry(
                    product_id=entry.product_id,
                    amount=entry.amount - take,
                    best_before_date=entry.best_before_date,
                    purchased_date=entry.purchased_date,
                    stock_id=uuid.uuid4().hex,
                    price=entry.price,
                    open=0,
                    location_id=entry.location_id,
                    shopping_location_id=entry.shopping_location_id,
                    note=entry.note,
                )
                self.session.add(new_entry)
                split_stock_id = new_entry.stock_id
            entry.amount = take
            entry.best_before_date = expiry
            entry.open = 1
            entry.opened_date = date.today()
            remaining -= take
            await add_log(
                self.session,
                actor=actor,
                product_id=entry.product_id,
                amount=take,
                transaction_type=TransactionType.PRODUCT_OPENED,
                stock_id=entry.stock_id,
                location_id=entry.location_id,
                opened_date=entry.opened_date,
                transaction_id=transaction_id,
                undo_data=json.dumps({"before": before, "split_stock_id": split_stock_id}),
                best_before_date=before["best_before_date"]
                and parse_date(before["best_before_date"]),
                purchased_date=entry.purchased_date,
                price=entry.price,
                shopping_location_id=entry.shopping_location_id,
                note=entry.note,
            )
            if (
                product.move_on_open
                and product.default_consume_location_id
                and entry.location_id is not None
                and product.default_consume_location_id != entry.location_id
            ):
                # Grocy keeps the opened entry when the transfer that follows fails.
                await self._before_side_effect()
                await self.transfer(
                    actor,
                    entry.product_id,
                    take,
                    entry.location_id,
                    product.default_consume_location_id,
                    stock_entry_id=entry.stock_id,
                    transaction_id=transaction_id,
                )
        await self.session.flush()
        return transaction_id

    async def transfer(
        self,
        actor: Actor,
        product_id: int,
        amount: Decimal,
        location_id_from: int,
        location_id_to: int,
        *,
        stock_entry_id: str | None = None,
        transaction_id: str | None = None,
    ) -> str:
        if location_id_from == location_id_to:
            raise GrocyError(
                "source and destination locations must differ", code="invalid_transfer"
            )
        if not amount.is_finite() or amount <= 0:
            raise GrocyError("amount must be positive", code="invalid_amount")
        product = await self.products.get_active(product_id)
        if product.enable_tare_weight_handling:
            raise GrocyError("Cannot transfer a tare weight product")
        source = await self._active_location(location_id_from, "Source location does not exist")
        target = await self._active_location(location_id_to, "Destination location does not exist")
        entries = await ordered_entries(self.session, product_id, location_id=location_id_from)
        if specific := specific_entry(stock_entry_id):
            entries = [entry for entry in entries if entry.stock_id == specific]
        if sum((entry.amount for entry in entries), Decimal("0")) < amount:
            raise GrocyError("insufficient stock at source", code="insufficient_stock")
        label_details = (
            await self.reads.product_details(product_id)
            if automatic_stock_labels_enabled() and product.auto_reprint_stock_label == 1
            else None
        )
        transaction_id = transaction_id or uuid.uuid4().hex
        remaining = amount
        for entry in entries:
            if remaining <= 0:
                break
            take = min(entry.amount, remaining)
            before = serialize_entry(entry)
            expiry = entry.best_before_date
            frozen_days = product.default_best_before_days_after_freezing
            if (
                freezing_enabled()
                and not source.is_freezer
                and target.is_freezer
                and (frozen_days > 0 or frozen_days == -1)
            ):
                expiry = due_date_after(frozen_days)
            elif (
                freezing_enabled()
                and source.is_freezer
                and not target.is_freezer
                and product.default_best_before_days_after_thawing > 0
            ):
                expiry = due_date_after(product.default_best_before_days_after_thawing)
            if label_details is not None and expiry != entry.best_before_date:
                await self._before_side_effect()
                await stock_label(
                    product_id,
                    label_details,
                    await self.reads.label_entry(entry),
                    expiry.isoformat() if expiry else None,
                    await self._label_locale(actor),
                )
            correlation_id = uuid.uuid4().hex
            await add_log(
                self.session,
                actor=actor,
                product_id=product_id,
                amount=-take,
                transaction_type=TransactionType.TRANSFER_FROM,
                stock_id=entry.stock_id,
                best_before_date=entry.best_before_date,
                purchased_date=entry.purchased_date,
                price=entry.price,
                opened_date=entry.opened_date,
                location_id=source.id,
                shopping_location_id=entry.shopping_location_id,
                note=entry.note,
                transaction_id=transaction_id,
                correlation_id=correlation_id,
                undo_data=json.dumps({"before": before}),
            )
            if take == entry.amount:
                destination = entry
                destination.location_id = target.id
                destination.best_before_date = expiry
            else:
                entry.amount -= take
                destination = StockEntry(
                    product_id=product_id,
                    amount=take,
                    stock_id=entry.stock_id,
                    best_before_date=expiry,
                    purchased_date=entry.purchased_date,
                    price=entry.price,
                    open=entry.open,
                    opened_date=entry.opened_date,
                    location_id=target.id,
                    shopping_location_id=entry.shopping_location_id,
                    note=entry.note,
                )
                self.session.add(destination)
            await self.session.flush()
            await add_log(
                self.session,
                actor=actor,
                product_id=product_id,
                amount=take,
                transaction_type=TransactionType.TRANSFER_TO,
                stock_id=destination.stock_id,
                best_before_date=expiry,
                purchased_date=destination.purchased_date,
                price=destination.price,
                opened_date=destination.opened_date,
                location_id=target.id,
                shopping_location_id=destination.shopping_location_id,
                note=destination.note,
                transaction_id=transaction_id,
                correlation_id=correlation_id,
            )
            remaining -= take
        await self.session.flush()
        return transaction_id

    async def inventory(
        self,
        actor: Actor,
        product_id: int,
        new_amount: Decimal,
        *,
        best_before_date: date | None = None,
        purchased_date: date | None = None,
        location_id: int | None = None,
        price: Decimal | None = None,
        shopping_location_id: int | None = None,
        note: str | None = None,
        stock_label_type: Any = 0,
    ) -> str:
        """Grocy's InventoryProduct: book the difference to the counted (gross) amount.

        A lower count is a consume with the inventory-correction type, so it also needs
        the shopping list auto-add that follows a consume.
        """
        product = await self.products.get_active(product_id)
        tare = product.enable_tare_weight_handling == 1
        container = product.tare_weight if tare else Decimal("0")
        current = await self.products.stock_amount(product_id)
        if new_amount < current + container:
            return await self.consume(
                actor,
                product_id,
                new_amount if tare else current - new_amount,
                transaction_type=TransactionType.INVENTORY_CORRECTION,
            )
        delta = new_amount - container - current
        if delta == 0:
            raise GrocyError(
                "The new amount cannot equal the current stock amount", code="invalid_amount"
            )
        last_price, last_shopping_location_id = await self.reads.last_purchase(product_id)
        if price is None and last_price is not None:
            price = Decimal(str(float(last_price)))
        if shopping_location_id is None:
            shopping_location_id = last_shopping_location_id
        return await self.purchase(
            actor,
            product_id,
            delta,
            best_before_date=best_before_date,
            purchased_date=purchased_date,
            location_id=location_id,
            price=price,
            shopping_location_id=shopping_location_id,
            note=note,
            exact_amount=True,
            transaction_type=TransactionType.INVENTORY_CORRECTION,
            stock_label_type=stock_label_type,
        )

    async def edit_entry(self, entry_id: int, *, actor: Actor, **fields: Any) -> list[dict]:
        entry = await self.session.get(StockEntry, entry_id)
        if entry is None:
            raise NotFoundError(f"Stock entry {entry_id} not found")
        before = serialize_entry(entry)
        transaction_id, correlation_id = uuid.uuid4().hex, uuid.uuid4().hex
        amount = fields.get("amount")
        if amount is not None:
            amount = Decimal(str(amount))
            if not amount.is_finite() or amount < 0:
                raise GrocyError("amount must be non-negative", code="invalid_amount")
        price = fields.get("price")
        if price is not None and (not Decimal(str(price)).is_finite() or price < 0):
            raise GrocyError("price must be non-negative", code="invalid_amount")
        old = await add_log(
            self.session,
            actor=actor,
            product_id=entry.product_id,
            amount=entry.amount,
            transaction_type=TransactionType.STOCK_EDIT_OLD,
            stock_id=entry.stock_id,
            best_before_date=entry.best_before_date,
            purchased_date=entry.purchased_date,
            price=entry.price,
            location_id=entry.location_id,
            shopping_location_id=entry.shopping_location_id,
            note=entry.note,
            stock_row_id=entry.id,
            transaction_id=transaction_id,
            correlation_id=correlation_id,
            opened_date=entry.opened_date,
            undo_data=json.dumps({"before": before}),
        )
        opened = fields.get("open")
        if opened is None or isinstance(opened, (dict, list)):
            # Grocy saves the stock-edit-old booking before BoolToInt rejects the value.
            await self._before_side_effect()
            raise argument_error("BoolToInt", 1, "bool", "bool", opened)
        if amount is not None:
            entry.amount = amount
        for key in (
            "best_before_date",
            "purchased_date",
            "price",
            "location_id",
            "shopping_location_id",
            "note",
        ):
            if key in fields:
                setattr(entry, key, fields[key])
        entry.open = int(truthy(opened))
        entry.opened_date = (entry.opened_date or date.today()) if entry.open else None
        new = await add_log(
            self.session,
            actor=actor,
            product_id=entry.product_id,
            amount=entry.amount,
            transaction_type=TransactionType.STOCK_EDIT_NEW,
            stock_id=entry.stock_id,
            best_before_date=entry.best_before_date,
            purchased_date=entry.purchased_date,
            price=entry.price,
            location_id=entry.location_id,
            shopping_location_id=entry.shopping_location_id,
            note=entry.note,
            stock_row_id=entry.id,
            transaction_id=transaction_id,
            correlation_id=correlation_id,
            opened_date=entry.opened_date,
        )
        if entry.amount == 0:
            await self.session.delete(entry)
        await compact_entries(self.session, entry.product_id)
        return [serialize_log(old), serialize_log(new)]
