from __future__ import annotations

from decimal import Decimal
from enum import Enum
from typing import Any

from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from grocy.compatibility.lessql import query_parameters
from grocy.compatibility.php import column_index_error, loose_equals, pdo_parameter, php_round
from grocy.core.actor import Actor
from grocy.core.errors import GrocyError, NotFoundError
from grocy.core.php_values import truthy
from grocy.db import rows as db
from grocy.db.models.catalog import Product
from grocy.db.models.shopping import ShoppingList, ShoppingListItem
from grocy.domains.content_editor import editor_document
from grocy.domains.custom_data import service as custom_data
from grocy.domains.products.service import ProductsService
from grocy.domains.stock import records
from grocy.domains.stock.barcode_lookup import barcode_lookup_plugin_name
from grocy.domains.stock.bookings import StockBookings
from grocy.domains.stock.reads import StockReads
from grocy.domains.units.service import PICKER_COLUMNS, UnitsService
from grocy.domains.users.service import UsersService


def native_list_selection(raw_query: bytes) -> tuple[Any, str | None]:
    """Keep the raw selector separately from LessQL's single PDO binding."""
    selected = query_parameters(raw_query).get("list", DEFAULT_SHOPPING_LIST_ID)
    # Explicit equality does not expand arrays to IN. array_merge renumbers
    # integer keys, and PDO accepts the exact named placeholder with one colon.
    binding = None
    if isinstance(selected, dict):
        position = 0
        for key, value in selected.items():
            if isinstance(key, int):
                valid = position == 0
                position += 1
            else:
                valid = key in {"1", ":1"}
            if not valid:
                raise column_index_error(caught=False)
            binding = pdo_parameter(value)
    else:
        binding = pdo_parameter(selected)
    return selected, binding


def notes_editor(description: str, locale: str) -> str:
    return editor_document(description, locale, label="Notes", channel="grocy-shopping-notes")


DEFAULT_SHOPPING_LIST_ID = 1


def round_amount(value: Any) -> Decimal:
    """PHP round($amount, 2), which Grocy applies to amounts it adds to a shopping list."""
    return Decimal(repr(php_round(float(value), 2)))


class Existing(Enum):
    """What upsert_item does with the product's existing shopping list item."""

    ADD = "add"
    RAISE = "raise"
    KEEP = "keep"


class ShoppingService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.products = ProductsService(session)

    async def lists(self) -> list[dict]:
        result = await self.session.execute(
            text(
                "SELECT id,name,description,item_count FROM shopping_lists_view "
                "ORDER BY name COLLATE NOCASE"
            )
        )
        return [dict(row) for row in result.mappings()]

    async def native_context(self, raw_query: bytes, locale: str) -> dict[str, Any]:
        """ShoppingList's raw PDO selection, distinct from the modern integer resource."""
        selected, binding = native_list_selection(raw_query)
        rows = await db.rows(
            self.session,
            "SELECT id,product_id,amount,note,done,qu_id FROM uihelper_shopping_list "
            "WHERE shopping_list_id=:list_id ORDER BY product_name COLLATE NOCASE",
            {"list_id": binding},
        )
        factors = await self.display_factors(binding)
        items = [
            {
                "id": row["id"],
                "product_id": row["product_id"],
                "amount": float(row["amount"]) * factors[row["id"]],
                "stock_amount": float(row["amount"]),
                "display_factor": factors[row["id"]],
                "note": row["note"],
                "done": bool(row["done"]),
                "qu_id": row["qu_id"],
            }
            for row in rows
        ]
        lists = await self.lists()
        shopping = next((row for row in lists if loose_equals(row["id"], selected)), None)
        return {
            "list_id": selected,
            "list": shopping,
            "items": items,
            "lists": lists,
            "products": await db.rows(
                self.session,
                "SELECT id,name,qu_id_stock,qu_id_purchase FROM products "
                "WHERE active=1 ORDER BY name COLLATE NOCASE",
            ),
            "units": await db.rows(
                self.session,
                "SELECT id,name,name_plural,plural_forms FROM quantity_units "
                "ORDER BY name COLLATE NOCASE",
            ),
            "notes_document": await run_in_threadpool(
                notes_editor, (shopping["description"] or "") if shopping else "", locale
            ),
        }

    async def editor(self, list_id: int | None = None) -> dict:
        shopping = None
        if list_id is not None:
            row = await self.session.get(ShoppingList, list_id)
            if row is None:
                raise NotFoundError(f"Shopping list {list_id} not found")
            shopping = {"id": row.id, "name": row.name}
        return {
            "list": shopping,
            "fields": await custom_data.fields(
                self.session, "shopping_lists", columns=custom_data.EDITOR_COLUMNS
            ),
            "values": await custom_data.values(self.session, "shopping_lists", list_id)
            if list_id is not None
            else {},
        }

    async def item_editor(self, item_id: int | None = None) -> dict:
        item = None
        if item_id is not None:
            row = await self.session.get(ShoppingListItem, item_id)
            if row is None:
                raise NotFoundError(f"Shopping item {item_id} not found")
            item = {
                "id": row.id,
                "shopping_list_id": row.shopping_list_id,
                "product_id": row.product_id,
                "amount": float(row.amount),
                "qu_id": row.qu_id,
                "note": row.note,
            }

        return {
            "item": item,
            "barcode_lookup_plugin_name": await barcode_lookup_plugin_name(),
            "lists": await self.lists(),
            "products": await db.rows(
                self.session,
                "SELECT id,name,qu_id_stock,qu_id_purchase FROM products "
                "WHERE active=1 ORDER BY name COLLATE NOCASE",
            ),
            "units": await db.rows(
                self.session,
                "SELECT id,name,name_plural,plural_forms FROM quantity_units "
                "WHERE active=1 ORDER BY name COLLATE NOCASE",
            ),
            "barcodes": await db.rows(
                self.session, "SELECT product_id,barcodes FROM product_barcodes_comma_separated"
            ),
            "conversions": await UnitsService(self.session).cached_conversions(
                columns=PICKER_COLUMNS
            ),
            "fields": await custom_data.fields(
                self.session, "shopping_list", columns=custom_data.EDITOR_COLUMNS
            ),
            "values": await custom_data.values(self.session, "shopping_list", item_id)
            if item_id is not None
            else {},
        }

    async def display_factors(self, shopping_list_id: int | str | None) -> dict[int, float]:
        """Per item: the factor from the product's stock unit to the item's unit, else 1."""
        rows = await db.rows(
            self.session,
            "SELECT sl.id,sl.product_id,sl.qu_id,p.qu_id_stock FROM shopping_list sl "
            "LEFT JOIN products p ON p.id=sl.product_id WHERE sl.shopping_list_id=:list_id",
            {"list_id": shopping_list_id},
        )
        factors = await UnitsService(self.session).cached_factor_table()
        return {
            row["id"]: float(factors.get((row["product_id"], row["qu_id_stock"], row["qu_id"]), 1))
            for row in rows
        }

    async def get_list(self, shopping_list_id: int = DEFAULT_SHOPPING_LIST_ID) -> dict:
        shopping_list = await self.ensure_list(shopping_list_id)
        stmt = (
            select(ShoppingListItem)
            .where(ShoppingListItem.shopping_list_id == shopping_list_id)
            .order_by(ShoppingListItem.id)
        )
        items = (await self.session.execute(stmt)).scalars().all()
        factors = await self.display_factors(shopping_list_id)
        return {
            "id": shopping_list.id,
            "name": shopping_list.name,
            "description": shopping_list.description,
            "items": [
                {
                    "id": item.id,
                    "product_id": item.product_id,
                    "amount": float(item.amount) * factors[item.id],
                    "stock_amount": float(item.amount),
                    "display_factor": factors[item.id],
                    "note": item.note,
                    "done": bool(item.done),
                    "qu_id": item.qu_id,
                }
                for item in items
            ],
        }

    async def ensure_list(self, shopping_list_id: int) -> ShoppingList:
        shopping_list = await self.session.get(ShoppingList, shopping_list_id)
        if shopping_list is None:
            raise NotFoundError(f"Shopping list {shopping_list_id} not found")
        return shopping_list

    async def upsert_item(
        self,
        product_id: int,
        amount: Decimal,
        *,
        shopping_list_id: int,
        qu_id: int | None,
        existing: Existing | None,
        same_list_only: bool = False,
        note: str | None = None,
    ) -> ShoppingListItem:
        """Add a product to a shopping list: the one shopping list writer.

        `existing` says what happens to the product's first item: ADD adds the amount,
        RAISE raises the amount to at least `amount` and moves the item to the list,
        KEEP leaves it. None always inserts a new item. Grocy looks up the item on every
        list, unless `same_list_only`. `qu_id` None means the product's purchase unit.
        """
        item = None
        if existing is not None:
            stmt = select(ShoppingListItem).where(ShoppingListItem.product_id == product_id)
            if same_list_only:
                stmt = stmt.where(ShoppingListItem.shopping_list_id == shopping_list_id)
            item = await self.session.scalar(stmt.order_by(ShoppingListItem.id).limit(1))
        if item is None:
            if qu_id is None:
                qu_id = (await self.products.get(product_id)).qu_id_purchase
            item = ShoppingListItem(
                product_id=product_id,
                amount=amount,
                qu_id=qu_id,
                shopping_list_id=shopping_list_id,
                note=note,
            )
            self.session.add(item)
        elif existing is Existing.ADD:
            item.amount += amount
        elif existing is Existing.RAISE and item.amount < amount:
            item.amount = amount
            item.shopping_list_id = shopping_list_id
        await self.session.flush()
        return item

    async def add_item(
        self,
        product_id: int,
        amount: Decimal = Decimal("1"),
        *,
        shopping_list_id: int = DEFAULT_SHOPPING_LIST_ID,
        note: str | None = None,
        qu_id: int | None = None,
    ) -> dict:
        """Add a new item; `amount` is in `qu_id`, the default being the purchase unit."""
        if not amount.is_finite() or amount <= 0:
            raise GrocyError("Amount must be positive", code="invalid_amount")
        product = await self.products.get(product_id)
        unit_id = qu_id or product.qu_id_purchase
        stock_amount = await UnitsService(self.session).convert(
            amount, unit_id, product.qu_id_stock, product_id=product_id
        )
        await self.ensure_list(shopping_list_id)
        item = await self.upsert_item(
            product_id,
            stock_amount,
            shopping_list_id=shopping_list_id,
            qu_id=unit_id,
            existing=None,
            note=note,
        )
        return {
            "id": item.id,
            "product_id": item.product_id,
            "amount": float(amount),
            "note": item.note,
            "done": bool(item.done),
            "qu_id": item.qu_id,
        }

    async def purchase_item(self, actor: Actor, shopping_list_id: int, item_id: int) -> dict:
        await self.ensure_list(shopping_list_id)
        item = await self.session.get(ShoppingListItem, item_id)
        if item is None:
            return {"purchased": False, "bookings": []}
        if item.shopping_list_id != shopping_list_id:
            raise NotFoundError("Shopping item not found in this list")
        if not item.done:
            raise GrocyError("Check the shopping item before recording its purchase")
        bookings = []
        purchased = item.product_id is not None
        if item.product_id is not None:
            transaction_id = await StockBookings(self.session).purchase(
                actor, item.product_id, item.amount, note=item.note
            )
            bookings = await records.transaction(self.session, transaction_id)
        await self.session.delete(item)
        await self.session.flush()
        return {"purchased": purchased, "bookings": bookings}

    async def add_missing_products(
        self, *, shopping_list_id: int = DEFAULT_SHOPPING_LIST_ID
    ) -> None:
        """Grocy's AddMissingProductsToShoppingList, with its 404 for an unknown list."""
        await self.ensure_list(shopping_list_id)
        await self._add_missing(shopping_list_id)

    async def _add_missing(self, shopping_list_id: int) -> None:
        missing = await StockReads(self.session).missing_products()
        units = await self._purchase_units([row["id"] for row in missing])
        for row in missing:
            await self.upsert_item(
                row["id"],
                round_amount(row["amount_missing"]),
                shopping_list_id=shopping_list_id,
                qu_id=units[row["id"]],
                existing=Existing.RAISE,
            )

    async def auto_add_missing(self, user_id: int) -> None:
        """Grocy's rule after a consume or open: refill the user's list below minimum stock."""
        users = UsersService(self.session)
        if not truthy(
            await users.setting(user_id, "shopping_list_auto_add_below_min_stock_amount")
        ):
            return
        list_id = await users.setting(
            user_id, "shopping_list_auto_add_below_min_stock_amount_list_id"
        )
        if not await db.value(
            self.session, "SELECT id FROM shopping_lists WHERE id=:id", {"id": list_id}
        ):
            raise GrocyError("Shopping list does not exist", code=None)
        await self._add_missing(int(list_id))

    async def add_overdue_products(
        self, *, shopping_list_id: int = DEFAULT_SHOPPING_LIST_ID
    ) -> None:
        await self._add_due_products("overdue", shopping_list_id)

    async def add_expired_products(
        self, *, shopping_list_id: int = DEFAULT_SHOPPING_LIST_ID
    ) -> None:
        await self._add_due_products("expired", shopping_list_id)

    async def _add_due_products(self, state: str, shopping_list_id: int) -> None:
        await self.ensure_list(shopping_list_id)
        states = await StockReads(self.session).due_states()
        product_ids = [product_id for product_id, row in states.items() if row[state]]
        units = await self._purchase_units(product_ids)
        for product_id in product_ids:
            await self.upsert_item(
                product_id,
                Decimal("1"),
                shopping_list_id=shopping_list_id,
                qu_id=units[product_id],
                existing=Existing.KEEP,
            )

    async def _purchase_units(self, product_ids: list[int]) -> dict[int, int]:
        if not product_ids:
            return {}
        rows = await self.session.execute(
            select(Product.id, Product.qu_id_purchase).where(Product.id.in_(product_ids))
        )
        return {row.id: row.qu_id_purchase for row in rows}

    async def clear_list(
        self,
        *,
        shopping_list_id: int = DEFAULT_SHOPPING_LIST_ID,
        done_only: bool = False,
    ) -> None:
        await self.ensure_list(shopping_list_id)
        stmt = delete(ShoppingListItem).where(ShoppingListItem.shopping_list_id == shopping_list_id)
        if done_only:
            stmt = stmt.where(ShoppingListItem.done == 1)
        await self.session.execute(stmt)

    async def add_product(
        self,
        product_id: int,
        amount: Decimal = Decimal("1"),
        *,
        shopping_list_id: int = DEFAULT_SHOPPING_LIST_ID,
        note: str | None = None,
        qu_id: Any = None,
    ) -> None:
        """Grocy's AddProductToShoppingList, where a `qu_id` of -1 means the purchase unit."""
        await self.ensure_list(shopping_list_id)
        product = await self.products.get(product_id)
        if not product.active:
            raise GrocyError("Product is inactive")
        item = await self.upsert_item(
            product_id,
            amount,
            shopping_list_id=shopping_list_id,
            qu_id=None if qu_id is None or loose_equals(qu_id, -1) else qu_id,
            existing=Existing.ADD,
            same_list_only=True,
            note=note,
        )
        item.note = note

    async def remove_product(
        self,
        user_id: int,
        product_id: int,
        amount: Decimal = Decimal("1"),
        *,
        shopping_list_id: int = DEFAULT_SHOPPING_LIST_ID,
    ) -> None:
        await self.ensure_list(shopping_list_id)
        # Grocy checks the given list but removes the product's first item on any list.
        stmt = (
            select(ShoppingListItem)
            .where(ShoppingListItem.product_id == product_id)
            .order_by(ShoppingListItem.id)
        )
        item = (await self.session.execute(stmt)).scalars().first()
        if item is None:
            return
        precision = await UsersService(self.session).setting(
            user_id, "stock_decimal_places_amounts"
        )
        item.amount -= amount
        if item.amount < Decimal("10") ** -max(1, int(precision)):
            await self.session.delete(item)
        await self.session.flush()
