"""Stock reads: current stock, product details, due and missing products, price history."""

from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from grocy.compatibility.lessql import query_parameters, query_rows
from grocy.compatibility.php import filter_bool
from grocy.core.errors import GrocyError, NotFoundError
from grocy.core.php_values import truthy
from grocy.db import rows as db
from grocy.db.models.catalog import Product
from grocy.db.models.stock import CachedLastPurchase, StockEntry, StockLog
from grocy.db.pinned_schema import SCHEMA
from grocy.domains.products.service import ProductsService
from grocy.domains.stock.history import StockHistory
from grocy.domains.stock.records import ordered_entries, serialize_entry


class StockReads:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.products = ProductsService(session)

    async def stock_amount(self, product_id: int) -> Decimal:
        """The product's own stock as an exact sum of its entries.

        Purchase and inventory compute in Decimal. The consume engine reads the
        stock_current view instead, because Grocy's ConsumeProduct compares floats.
        """
        stmt = select(StockEntry.amount).where(StockEntry.product_id == product_id)
        amounts = (await self.session.execute(stmt)).scalars().all()
        return sum((amount for amount in amounts), Decimal("0"))

    async def product_stock_rows(
        self, product_id: int, raw_query: bytes, *, next_use: bool
    ) -> list[dict[str, Any]]:
        """Grocy's stock rows of a product, with its sub products on request.

        next_use reads the stock entries in use order, else the amounts per location.
        """
        parameters = query_parameters(raw_query)
        where = "product_id = ?"
        bindings: tuple[int, ...] = (product_id,)
        if filter_bool(parameters.get("include_sub_products")):
            where = (
                "product_id = ? OR product_id IN "
                "(SELECT sub_product_id FROM products_resolved WHERE parent_product_id = ?)"
            )
            bindings = (product_id, product_id)
        table = "stock_current_locations"
        if next_use:
            table = "stock_next_use"
            where = f"({where}) AND open IN (0, 1)"
        return await query_rows(self.session, table, parameters, where=where, bindings=bindings)

    async def location_entries(self, location_id: str, raw_query: bytes) -> list[dict[str, Any]]:
        """Grocy's stock rows of one active location, filtered by the request query."""
        exists = await db.value(
            self.session,
            "SELECT 1 FROM locations WHERE id=:location AND active=1",
            {"location": location_id},
        )
        if not exists:
            raise GrocyError("Location does not exist", status_code=500, code=None)
        return await query_rows(
            self.session,
            "stock",
            query_parameters(raw_query),
            where="location_id = ?",
            bindings=(location_id,),
            columns=SCHEMA["tables"]["stock"],
        )

    async def list_inventory(
        self,
        *,
        product_id: int | None = None,
        location_id: int | None = None,
        include_sub_products: bool = False,
    ) -> list[dict]:
        stmt = select(StockEntry)
        if product_id is not None:
            stmt = stmt.where(StockEntry.product_id == product_id)
        if location_id is not None:
            stmt = stmt.where(StockEntry.location_id == location_id)
        if product_id is not None:
            rows = await ordered_entries(self.session, product_id, location_id=location_id)
            if include_sub_products:
                for child_id in (await self.products.child_ids(product_id))[1:]:
                    rows.extend(
                        await ordered_entries(self.session, child_id, location_id=location_id)
                    )
        else:
            rows = list((await self.session.execute(stmt.order_by(StockEntry.id))).scalars().all())
        return [serialize_entry(row) for row in rows]

    async def current_stock(self) -> list[dict]:
        rows = (await self.session.execute(text("SELECT * FROM stock_current"))).mappings().all()
        result, seen = [], set()
        for row in rows:
            product_id = row["product_id"]
            if product_id in seen:
                continue
            seen.add(product_id)
            product = await self.products.get(product_id)
            result.append({**dict(row), "product": self.products.serialize(product)})
        return result

    async def product_details(self, product_id: int) -> dict:
        return await self._native_product_details(await self.products.get_active(product_id))

    async def last_purchase(self, product_id: int) -> tuple[Decimal | None, int | None]:
        cached = await self.session.scalar(
            select(CachedLastPurchase).where(CachedLastPurchase.product_id == product_id)
        )
        if cached is not None:
            return cached.price, cached.shopping_location_id
        logs = list(
            (
                await self.session.execute(
                    select(StockLog).where(StockLog.product_id == product_id).order_by(StockLog.id)
                )
            )
            .scalars()
            .all()
        )
        history = StockHistory(logs)
        if history.last is None:
            return None, None
        return history.last_price, history.last.shopping_location_id

    async def _native_product_details(self, product: Product) -> dict[str, Any]:
        details = await self._details_row("uihelper_product_details", product.id)
        if details is None:
            raise NotFoundError("Product not found")
        current = (
            (
                await self.session.execute(
                    text("SELECT * FROM stock_current WHERE product_id=:id"), {"id": product.id}
                )
            )
            .mappings()
            .first()
        )
        barcodes = (
            (
                await self.session.execute(
                    text("SELECT * FROM product_barcodes WHERE product_id=:id"), {"id": product.id}
                )
            )
            .mappings()
            .all()
        )
        result: dict[str, Any] = {
            "product": await self._details_row("products", product.id),
            "product_barcodes": [dict(row) for row in barcodes],
            "location": await self._details_row("locations", product.location_id),
            "default_consume_location": await self._details_row(
                "locations",
                product.default_consume_location_id
                if truthy(product.default_consume_location_id)
                else None,
            ),
            "default_shopping_location_id": product.shopping_location_id,
            "has_childs": truthy(details["has_childs"]),
        }
        for target, source in (
            ("stock_amount", "amount"),
            ("stock_value", "value"),
            ("stock_amount_opened", "amount_opened"),
            ("stock_amount_aggregated", "amount_aggregated"),
            ("stock_amount_opened_aggregated", "amount_opened_aggregated"),
            ("is_aggregated_amount", "is_aggregated_amount"),
        ):
            result[target] = current[source] if current is not None else 0
        for target, source in (
            ("last_purchased", "last_purchased_date"),
            ("last_used", "last_used_date"),
            ("last_price", "last_purchased_price"),
            ("avg_price", "average_price"),
            ("current_price", "current_price"),
            ("oldest_price", "current_price"),
            ("last_shopping_location_id", "last_purchased_shopping_location_id"),
            ("next_due_date", "next_due_date"),
            ("average_shelf_life_days", "average_shelf_life_days"),
            ("spoil_rate_percent", "spoil_rate"),
            ("qu_conversion_factor_purchase_to_stock", "qu_factor_purchase_to_stock"),
            ("qu_conversion_factor_price_to_stock", "qu_factor_price_to_stock"),
        ):
            result[target] = details[source]
        for key, unit_id in (
            ("quantity_unit_stock", product.qu_id_stock),
            ("default_quantity_unit_purchase", product.qu_id_purchase),
            ("default_quantity_unit_consume", product.qu_id_consume),
            ("quantity_unit_price", product.qu_id_price),
        ):
            result[key] = await self._details_row("quantity_units", unit_id)
        return result

    async def label_entry(self, entry: StockEntry) -> dict[str, Any]:
        priority = await self.session.scalar(
            text("SELECT priority FROM stock_next_use WHERE id = :id"), {"id": entry.id}
        )
        return {**serialize_entry(entry), "priority": priority}

    async def _details_row(
        self,
        table: Literal[
            "products",
            "quantity_units",
            "locations",
            "shopping_locations",
            "uihelper_product_details",
        ],
        object_id: int | None,
    ) -> dict[str, Any] | None:
        if object_id is None:
            return None
        projection = (
            ",".join(f'"{column}"' for column in SCHEMA["tables"]["products"])
            if table == "products"
            else "*"
        )
        row = (
            (
                await self.session.execute(
                    text(f"SELECT {projection} FROM {table} WHERE id = :id"), {"id": object_id}
                )
            )
            .mappings()
            .first()
        )
        return dict(row) if row is not None else None

    async def due_states(self, due_soon_days: int = 5) -> dict[int, dict[str, Any]]:
        """Per product in stock: whether it is due soon, overdue or expired."""
        states = await db.rows(
            self.session,
            "SELECT product_id, "
            "best_before_date <= date('now', :days) "
            "AND best_before_date >= date() AS due, "
            "best_before_date <= date('now', '-1 days') AS overdue, "
            "best_before_date < date() AND due_type = 2 AS expired "
            "FROM stock_current",
            {"days": f"{due_soon_days} days"},
        )
        return {row["product_id"]: row for row in states}

    async def missing_products(self) -> list[dict[str, Any]]:
        """The `stock_missing_products` rows: products below their minimum stock amount."""
        return await db.rows(self.session, "SELECT * FROM stock_missing_products")

    async def volatile(self, due_soon_days: int = 5) -> dict:
        current = await self.current_stock()
        by_product = await self.due_states(due_soon_days)
        due_products, overdue_products, expired_products = [], [], []
        for row in current:
            state = by_product[row["product_id"]]
            if state["due"]:
                due_products.append(row)
            if state["overdue"]:
                overdue_products.append(row)
            if state["expired"]:
                expired_products.append(row)
        missing_products = []
        for row in await self.missing_products():
            product = await self.products.get(row["id"])
            missing_products.append({**row, "product": self.products.serialize(product)})
        return {
            "due_products": due_products,
            "overdue_products": overdue_products,
            "expired_products": expired_products,
            "missing_products": missing_products,
        }

    async def price_history(self, product_id: int) -> list[dict]:
        await self.products.get_active(product_id)
        rows = (
            (
                await self.session.execute(
                    text(
                        "SELECT purchased_date, price, shopping_location_id "
                        "FROM products_price_history "
                        "WHERE product_id=:id ORDER BY purchased_date DESC"
                    ),
                    {"id": product_id},
                )
            )
            .mappings()
            .all()
        )
        return [
            {
                "date": row["purchased_date"],
                "price": row["price"],
                "shopping_location": await self._details_row(
                    "shopping_locations", row["shopping_location_id"]
                ),
            }
            for row in rows
        ]
