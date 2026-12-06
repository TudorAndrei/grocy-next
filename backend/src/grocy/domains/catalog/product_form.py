"""The native ProductEditForm row, its choice catalogs, and the per-field options."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from grocy.core.errors import NotFoundError
from grocy.db.rows import rows, value
from grocy.domains.custom_data import service as custom_data
from grocy.domains.system.page import page_context

_CONNECTED_UNITS = (
    "id IN (SELECT to_qu_id FROM cache__quantity_unit_conversions_resolved WHERE product_id=:id)"
)


def _stock_unit_condition(product_id: int | None) -> str:
    """Stock units: connected by a conversion, or any unit while the product has no stock log."""
    if product_id is None:
        return "1"
    return f"{_CONNECTED_UNITS} OR NOT EXISTS(SELECT 1 FROM stock_log WHERE product_id=:id)"


async def _choices(session: AsyncSession, product_id: int | None) -> dict[str, Any]:
    parameters = {"id": product_id}
    existing = product_id is not None
    return {
        # ProductEditForm sorts locations without COLLATE NOCASE when creating a product.
        "locations": await rows(
            session,
            "SELECT * FROM locations WHERE active=1 ORDER BY name"
            + (" COLLATE NOCASE" if existing else ""),
        ),
        "shopping_locations": await rows(
            session, "SELECT * FROM shopping_locations WHERE active=1 ORDER BY name COLLATE NOCASE"
        ),
        "product_groups": await rows(
            session, "SELECT * FROM product_groups WHERE active=1 ORDER BY name COLLATE NOCASE"
        ),
        "parents": await rows(
            session,
            "SELECT * FROM products WHERE parent_product_id IS NULL AND active=1 "
            + ("AND id != :id " if existing else "")
            + "ORDER BY name COLLATE NOCASE",
            parameters,
        ),
        "stock_units": await rows(
            session,
            f"SELECT * FROM quantity_units WHERE {_stock_unit_condition(product_id)} "
            "ORDER BY name COLLATE NOCASE",
            parameters,
        ),
        "referenced_units": await rows(
            session,
            "SELECT * FROM quantity_units WHERE active=1 "
            + (f"AND {_CONNECTED_UNITS} " if existing else "")
            + "ORDER BY name COLLATE NOCASE",
            parameters,
        ),
        "parent_disabled": existing
        and bool(
            await value(
                session,
                "SELECT EXISTS(SELECT 1 FROM products WHERE parent_product_id=:id)",
                parameters,
            )
        ),
        "conversions": await rows(
            session,
            "SELECT from_qu_id,to_qu_id,factor FROM cache__quantity_unit_conversions_resolved "
            "WHERE product_id=:id",
            parameters,
        )
        if existing
        else [],
    }


def _options(choices: dict[str, Any]) -> dict[str, Any]:
    def ids(name: str) -> list[int]:
        return [record["id"] for record in choices[name]]

    return {
        "references": {
            "location_id": ids("locations"),
            "default_consume_location_id": ids("locations"),
            "shopping_location_id": ids("shopping_locations"),
            "product_group_id": ids("product_groups"),
            "parent_product_id": ids("parents"),
            "qu_id_stock": ids("stock_units"),
            "qu_id_purchase": ids("referenced_units"),
            "qu_id_consume": ids("referenced_units"),
            "qu_id_price": ids("referenced_units"),
        },
        "parent_disabled": choices["parent_disabled"],
        "conversions": choices["conversions"],
    }


async def product_form_options(session: AsyncSession, product_id: int | None) -> dict[str, Any]:
    if product_id is not None and not await value(
        session, "SELECT EXISTS(SELECT 1 FROM products WHERE id=:id)", {"id": product_id}
    ):
        raise NotFoundError("Product not found")
    return _options(await _choices(session, product_id))


async def native_product_editor(
    session: AsyncSession, row: str, user_id: int, locale: str
) -> dict[str, Any]:
    product = None
    if row != "new":
        product = await rows(session, "SELECT * FROM products WHERE id=:id LIMIT 1", {"id": row})
        if not product:
            raise NotFoundError("Product not found")
        product = product[0]
        # The rendered form sets EditObjectId to product.id before UserfieldsForm.Load.
        # Using its raw route alias here would select a different TEXT object ID.
        values = await custom_data.values(session, "products", product["id"])
        product["userfields"] = values or None
    identity = product["id"] if product is not None else None
    choices = await _choices(session, identity)
    # The template also receives every active unit for its related tables. Keep
    # that catalog alongside inactive units eligible for the Stock unit picker.
    units = await rows(
        session,
        f"SELECT * FROM quantity_units WHERE active=1 OR ({_stock_unit_condition(identity)}) "
        "ORDER BY name COLLATE NOCASE",
        {"id": identity},
    )
    return {
        "mode": "edit" if product is not None else "create",
        "product": product,
        "references": {
            "locations": choices["locations"],
            "quantity_units": units,
            "shopping_locations": choices["shopping_locations"],
            "product_groups": choices["product_groups"],
            "products": choices["parents"],
        },
        "options": _options(choices),
        "fields": await custom_data.fields(session, "products"),
        **await page_context(session, user_id, locale),
    }
