"""Meal plan entries consumed from stock (v2 API)."""

from decimal import Decimal
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from grocy.core.actor import Actor
from grocy.core.errors import GrocyError, NotFoundError
from grocy.db.models.mealplan import MealPlanEntry
from grocy.domains.products.service import ProductsService
from grocy.domains.recipes.service import RecipesService
from grocy.domains.shopping.service import ShoppingService
from grocy.domains.stock import records
from grocy.domains.stock.bookings import StockBookings
from grocy.domains.units.service import UnitsService


async def consume_meal(session: AsyncSession, actor: Actor, entry_id: int) -> dict[str, Any]:
    """Consume a meal's recipe or product and mark the meal as done."""
    entry = await session.get(MealPlanEntry, entry_id)
    if entry is None:
        raise NotFoundError("Meal plan entry not found")
    if entry.done:
        raise GrocyError("Meal is already completed", code="invalid_state")
    actor.require("STOCK_CONSUME")
    result: Any
    if entry.type == "recipe" and entry.recipe_id:
        result = await RecipesService(session).consume(
            actor, entry.recipe_id, servings=entry.recipe_servings
        )
    elif entry.type == "product" and entry.product_id:
        product = await ProductsService(session).get(entry.product_id)
        amount = await UnitsService(session).convert(
            Decimal(entry.product_amount or 1),
            entry.product_qu_id or product.qu_id_stock,
            product.qu_id_stock,
            product_id=product.id,
        )
        transaction_id = await StockBookings(session).consume(
            actor, product.id, amount, exact_amount=True, require_selected_stock=True
        )
        await ShoppingService(session).auto_add_missing(actor.user_id)
        result = await records.transaction(session, transaction_id)
    else:
        result = {"bookings": []}
    entry.done = 1
    await session.flush()
    return {"entry_id": entry.id, "done": True, "result": result}


async def add_meal_to_shopping_list(
    session: AsyncSession, entry_id: int, shopping_list_id: int
) -> dict[str, Any]:
    """Add the missing ingredients of a recipe meal; the caller commits."""
    entry = await session.get(MealPlanEntry, entry_id)
    if entry is None:
        raise NotFoundError("Meal plan entry not found")
    if entry.type != "recipe" or not entry.recipe_id:
        raise GrocyError("This meal has no recipe")
    return await RecipesService(session).add_missing_to_shopping_list(
        entry.recipe_id, servings=entry.recipe_servings, shopping_list_id=shopping_list_id
    )
