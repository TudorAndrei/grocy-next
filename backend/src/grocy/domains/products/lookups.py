"""Picker lists of the product forms: products, locations, stores, units and barcodes."""

from typing import Any, Literal

from sqlalchemy.ext.asyncio import AsyncSession

from grocy.db import rows as db

ChoiceTable = Literal["products", "locations", "shopping_locations", "product_groups"]

_IN_STOCK = "id IN (SELECT product_id FROM stock_current WHERE amount_aggregated>0)"


async def active_choices(session: AsyncSession, table: ChoiceTable) -> list[dict[str, Any]]:
    """The id and name of each active row, by name."""
    return await db.rows(
        session, f"SELECT id,name FROM {table} WHERE active=1 ORDER BY name COLLATE NOCASE"
    )


async def product_choices(
    session: AsyncSession,
    *,
    own_stock_only: bool = False,
    in_stock_only: bool = False,
    binary_order: bool = False,
) -> list[dict[str, Any]]:
    """Active products with their stock and purchase units."""
    conditions = ["active=1"]
    if own_stock_only:
        conditions.append("no_own_stock=0")
    if in_stock_only:
        conditions.append(_IN_STOCK)
    order = "name" if binary_order else "name COLLATE NOCASE"
    return await db.rows(
        session,
        "SELECT id,name,qu_id_stock,qu_id_purchase FROM products "
        f"WHERE {' AND '.join(conditions)} ORDER BY {order}",
    )


async def location_choices(session: AsyncSession, *, active_only: bool) -> list[dict[str, Any]]:
    return await db.rows(
        session,
        "SELECT id,name,is_freezer FROM locations "
        + ("WHERE active=1 " if active_only else "")
        + "ORDER BY name COLLATE NOCASE",
    )


async def unit_choices(session: AsyncSession, *, active_only: bool) -> list[dict[str, Any]]:
    return await db.rows(
        session,
        "SELECT id,name,name_plural,plural_forms FROM quantity_units "
        + ("WHERE active=1 " if active_only else "")
        + "ORDER BY name COLLATE NOCASE",
    )


async def product_barcodes(
    session: AsyncSession, *, columns: str = "product_id,barcodes"
) -> list[dict[str, Any]]:
    """The barcodes of each active product, comma separated."""
    return await db.rows(session, f"SELECT {columns} FROM product_barcodes_comma_separated")
