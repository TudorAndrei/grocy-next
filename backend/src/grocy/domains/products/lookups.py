"""Picker lists of the product forms: products, locations, stores, units and barcodes."""

from typing import Any, Literal

from sqlalchemy.ext.asyncio import AsyncSession

from grocy.db import rows as db
from grocy.domains.products.barcode_plugins import barcode_lookup_plugin_name
from grocy.domains.units.service import UnitsService

ChoiceTable = Literal[
    "products",
    "locations",
    "shopping_locations",
    "product_groups",
    "quantity_units",
    "task_categories",
]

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


async def product_rows(session: AsyncSession, *, active_only: bool = False) -> list[dict[str, Any]]:
    """Every product column, by name, for the Grocy pages that read more than a picker."""
    where = " WHERE active=1" if active_only else ""
    return await db.rows(session, f"SELECT * FROM products{where} ORDER BY name COLLATE NOCASE")


async def unit_rows(session: AsyncSession, *, by_name: bool) -> list[dict[str, Any]]:
    """Every quantity unit column, by name or in table order, as the Grocy page reads them."""
    order = " ORDER BY name COLLATE NOCASE" if by_name else ""
    return await db.rows(session, f"SELECT * FROM quantity_units{order}")


async def product_picker(session: AsyncSession, *, full_rows: bool = False) -> dict[str, Any]:
    """What the native product picker reads besides the products: the barcode plugin,
    each product's barcodes and the saved resolved conversions.

    The picker uses the first matching saved conversion row and its unit names, so the
    rows keep their saved order and values. full_rows selects every column.
    """
    barcodes = "*" if full_rows else "product_id,barcodes"
    conversions = (
        "*" if full_rows else "product_id,from_qu_id,to_qu_id,factor,to_qu_name,to_qu_name_plural"
    )
    return {
        "barcode_lookup_plugin_name": await barcode_lookup_plugin_name(),
        "barcodes": await db.rows(
            session, f"SELECT {barcodes} FROM product_barcodes_comma_separated"
        ),
        "conversions": await UnitsService(session).cached_conversions(columns=conversions),
    }


async def resolved_conversions(session: AsyncSession, product: str | None) -> dict[str, Any]:
    """The resolved conversions of a product, else the global ones, with the active units."""
    selected = (
        None
        if product is None
        else await db.row(session, "SELECT id,name FROM products WHERE id=:id", {"id": product})
    )
    rows = await UnitsService(session).cached_conversions(
        selected["id"] if selected is not None else None, columns="id,from_qu_id,to_qu_id,factor"
    )
    return {
        "product": selected,
        "rows": rows,
        "units": await unit_choices(session, active_only=True),
    }
