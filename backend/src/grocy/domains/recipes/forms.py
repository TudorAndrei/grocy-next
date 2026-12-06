"""Native recipe form inputs, without changing the compatibility write APIs."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from grocy.compatibility.sanitizer import render_html
from grocy.core.errors import NotFoundError
from grocy.db import rows as db
from grocy.domains.custom_data import service as custom_data
from grocy.domains.products import lookups
from grocy.domains.products.barcode_plugins import barcode_lookup_plugin_name
from grocy.domains.units.service import UnitsService


async def _selected(session: AsyncSession, table: str, identity: int) -> dict[str, Any]:
    # Table names are internal constants; identities remain bound parameters.
    rows = await db.rows(session, f"SELECT * FROM {table} WHERE id=:id", {"id": identity})
    if not rows:
        raise NotFoundError("Recipe not found" if table == "recipes" else "Ingredient not found")
    return rows[0]


async def recipe_form_context(session: AsyncSession, recipe_id: int | None) -> dict[str, Any]:
    recipe = await _selected(session, "recipes", recipe_id) if recipe_id is not None else None
    positions = await db.rows(
        session, "SELECT * FROM recipes_pos WHERE recipe_id=:id", {"id": recipe_id}
    )
    for position in positions:
        position["note_html"] = render_html(position["note"] or "")
    return {
        "recipe": recipe,
        "positions": positions,
        "nestings": await db.rows(
            session, "SELECT * FROM recipes_nestings WHERE recipe_id=:id", {"id": recipe_id}
        ),
        "recipes": await db.rows(
            session, "SELECT * FROM recipes WHERE type='normal' ORDER BY name COLLATE NOCASE"
        ),
        "products": await db.rows(session, "SELECT * FROM products ORDER BY name COLLATE NOCASE"),
        "units": await db.rows(session, "SELECT * FROM quantity_units"),
        "conversions": await UnitsService(session).cached_conversions(),
        "fields": await custom_data.fields(session, "recipes"),
        "values": (
            await custom_data.values(session, "recipes", recipe_id) if recipe_id is not None else {}
        ),
    }


async def recipe_ingredient_context(
    session: AsyncSession, recipe_id: int, position_id: int | None
) -> dict[str, Any]:
    recipe = await _selected(session, "recipes", recipe_id)
    # Native edit selects the position independently from the requested parent recipe.
    position = (
        await _selected(session, "recipes_pos", position_id) if position_id is not None else None
    )
    active = " WHERE active=1" if position is None else ""
    return {
        "recipe": recipe,
        "position": position,
        "products": await db.rows(
            session, "SELECT * FROM products" + active + " ORDER BY name COLLATE NOCASE"
        ),
        "barcodes": await lookups.product_barcodes(session, columns="*"),
        "units": await db.rows(
            session, "SELECT * FROM quantity_units ORDER BY name COLLATE NOCASE"
        ),
        "conversions": await UnitsService(session).cached_conversions(),
        "barcode_lookup_plugin_name": await barcode_lookup_plugin_name(),
    }
