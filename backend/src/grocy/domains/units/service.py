from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from grocy.core.errors import GrocyError
from grocy.db import rows as db
from grocy.db.models.catalog import Product, QuantityUnit
from grocy.db.models.units import QuantityUnitConversion
from grocy.db.types import database_time

PICKER_COLUMNS = "product_id,from_qu_id,to_qu_id,factor,to_qu_name,to_qu_name_plural"
_ALL_PRODUCTS = object()


class UnitsService:
    """Unit conversions.

    The cached_* reads return Grocy's stored resolution
    (cache__quantity_unit_conversions_resolved), which Grocy's pages and printers
    use. convert() resolves for the v2 API and falls back to the product factor
    and a search over direct conversions when no resolved row exists.
    """

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def cached_conversions(
        self, product_id: object = _ALL_PRODUCTS, *, columns: str = "*"
    ) -> list[dict]:
        """Resolved rows: all, of one product, or with product_id None the global rows."""
        statement = f"SELECT {columns} FROM cache__quantity_unit_conversions_resolved"
        if product_id is _ALL_PRODUCTS:
            return await db.rows(self.session, statement)
        if product_id is None:
            return await db.rows(self.session, statement + " WHERE product_id IS NULL")
        return await db.rows(self.session, statement + " WHERE product_id=:id", {"id": product_id})

    async def cached_factor(self, product_id: Any, from_qu_id: Any, to_qu_id: Any) -> Any:
        """The first resolved factor, bound positionally like Grocy's LessQL query; or None."""
        return await db.value(
            self.session,
            "SELECT factor FROM `cache__quantity_unit_conversions_resolved` "
            "WHERE (product_id = ? AND from_qu_id = ? AND to_qu_id = ?)",
            (product_id, from_qu_id, to_qu_id),
        )

    async def cached_factor_table(self) -> dict[tuple[Any, Any, Any], Any]:
        """Every resolved factor by (product_id, from_qu_id, to_qu_id), the first row winning."""
        table: dict[tuple[Any, Any, Any], Any] = {}
        for row in await self.cached_conversions(columns="product_id,from_qu_id,to_qu_id,factor"):
            table.setdefault((row["product_id"], row["from_qu_id"], row["to_qu_id"]), row["factor"])
        return table

    async def cached_factor_or_one(
        self, product_id: Any, from_qu_id: Any, to_qu_id: Any
    ) -> Decimal:
        """Grocy's factor for stock bookings and merges: the cached one, else no conversion."""
        factor = await self.cached_factor(product_id, from_qu_id, to_qu_id)
        return Decimal("1") if factor is None else Decimal(str(factor))

    async def list_conversions(
        self,
        *,
        product_id: int | None = None,
    ) -> list[QuantityUnitConversion]:
        stmt = select(QuantityUnitConversion).order_by(QuantityUnitConversion.id)
        if product_id is not None:
            stmt = stmt.where(
                or_(
                    QuantityUnitConversion.product_id == product_id,
                    QuantityUnitConversion.product_id.is_(None),
                )
            )
        return list((await self.session.execute(stmt)).scalars().all())

    async def convert(
        self,
        amount: Decimal,
        from_qu_id: int,
        to_qu_id: int,
        *,
        product_id: int | None = None,
    ) -> Decimal:
        if from_qu_id == to_qu_id:
            return amount
        factor = await self._resolve_factor(from_qu_id, to_qu_id, product_id=product_id)
        if factor is None:
            raise GrocyError(
                f"no conversion path from {from_qu_id} to {to_qu_id}",
                code="missing_conversion",
            )
        return amount * factor

    async def _resolve_factor(
        self,
        from_qu_id: int,
        to_qu_id: int,
        *,
        product_id: int | None,
    ) -> Decimal | None:
        if product_id is not None:
            resolved = await self.session.scalar(
                text(
                    "SELECT factor FROM quantity_unit_conversions_resolved "
                    "WHERE product_id = :product_id AND from_qu_id = :from_id "
                    "AND to_qu_id = :to_id LIMIT 1"
                ),
                {"product_id": product_id, "from_id": from_qu_id, "to_id": to_qu_id},
            )
            if resolved is not None:
                return Decimal(str(resolved))
            product = await self.session.get(Product, product_id)
            if product is not None:
                if from_qu_id == product.qu_id_purchase and to_qu_id == product.qu_id_stock:
                    return Decimal(product.qu_factor_purchase_to_stock)
                if (
                    from_qu_id == product.qu_id_stock
                    and to_qu_id == product.qu_id_purchase
                    and product.qu_factor_purchase_to_stock != 0
                ):
                    return Decimal("1") / Decimal(product.qu_factor_purchase_to_stock)

        edges = await self._conversion_edges(product_id=product_id)
        visited = {from_qu_id: Decimal("1")}
        queue = [from_qu_id]
        while queue:
            current = queue.pop(0)
            if current == to_qu_id:
                return visited[current]
            for nxt, factor in edges.get(current, []):
                if nxt in visited:
                    continue
                visited[nxt] = visited[current] * factor
                queue.append(nxt)
        return None

    async def _conversion_edges(
        self,
        *,
        product_id: int | None,
    ) -> dict[int, list[tuple[int, Decimal]]]:
        rows = await self.list_conversions(product_id=product_id)
        product_rows = [r for r in rows if product_id is not None and r.product_id == product_id]
        global_rows = [r for r in rows if r.product_id is None]
        preferred = product_rows + global_rows
        edges: dict[int, list[tuple[int, Decimal]]] = {}
        for row in preferred:
            edges.setdefault(row.from_qu_id, []).append((row.to_qu_id, Decimal(row.factor)))
            if row.factor != 0:
                edges.setdefault(row.to_qu_id, []).append(
                    (row.from_qu_id, Decimal("1") / Decimal(row.factor))
                )
        return edges

    def serialize_unit(self, unit: QuantityUnit) -> dict:
        return {
            "id": unit.id,
            "name": unit.name,
            "name_plural": unit.name_plural,
            "description": unit.description,
            "active": unit.active,
            "plural_forms": unit.plural_forms,
            "row_created_timestamp": database_time(unit.row_created_timestamp),
        }
