"""Recipe ingredients with nested recipes, scaled to a number of servings."""

from decimal import ROUND_CEILING, Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from grocy.core.errors import GrocyError, NotFoundError
from grocy.db.models.recipes import Recipe, RecipeNesting


async def load_recipe(session: AsyncSession, recipe_id: int) -> Recipe:
    """The recipe with its positions."""
    stmt = select(Recipe).options(selectinload(Recipe.positions)).where(Recipe.id == recipe_id)
    found = (await session.execute(stmt)).scalars().first()
    if found is None:
        raise NotFoundError(f"Recipe {recipe_id} not found")
    return found


def scale(recipe: Recipe, servings: Decimal | None) -> Decimal:
    target = servings if servings is not None else Decimal(recipe.desired_servings)
    if target <= 0 or recipe.base_servings <= 0:
        raise GrocyError("Servings must be positive", code="invalid_amount")
    return target / Decimal(recipe.base_servings)


async def scaled_ingredients(
    session: AsyncSession, recipe: Recipe, servings: Decimal | None = None
) -> tuple[Decimal, list[dict]]:
    """The target servings and every ingredient, nested recipes included."""
    target = servings if servings is not None else Decimal(recipe.desired_servings)
    return target, await expanded_positions(session, recipe, scale(recipe, servings))


async def expanded_positions(session: AsyncSession, recipe: Recipe, factor: Decimal) -> list[dict]:
    """Each ingredient scaled by factor. rounded_amount is the amount that stock must
    hold: rounded up to a whole number for an ingredient marked round_up."""
    positions: list[dict] = []
    await _collect_positions(session, recipe, factor, positions, stack=set())
    return positions


async def _collect_positions(
    session: AsyncSession,
    recipe: Recipe,
    factor: Decimal,
    out: list[dict],
    *,
    stack: set[int],
) -> None:
    if recipe.id in stack:
        raise GrocyError("recipe nesting cycle detected", code="recipe_cycle")
    stack.add(recipe.id)
    for pos in recipe.positions:
        amount = Decimal(pos.amount) * factor
        out.append(
            {
                "product_id": pos.product_id,
                "amount": amount,
                "rounded_amount": (
                    amount.to_integral_value(rounding=ROUND_CEILING) if pos.round_up else amount
                ),
                "qu_id": pos.qu_id,
                "price_factor": Decimal(pos.price_factor),
                "only_check_single_unit_in_stock": pos.only_check_single_unit_in_stock,
                "not_check_stock_fulfillment": bool(
                    pos.not_check_stock_fulfillment or recipe.not_check_stock_fulfillment
                ),
            }
        )
    nestings = (
        (await session.execute(select(RecipeNesting).where(RecipeNesting.recipe_id == recipe.id)))
        .scalars()
        .all()
    )
    for nesting in nestings:
        child = await load_recipe(session, nesting.includes_recipe_id)
        child_factor = factor * (
            Decimal(nesting.servings) / (Decimal(child.base_servings) or Decimal("1"))
        )
        await _collect_positions(session, child, child_factor, out, stack=stack)
    stack.remove(recipe.id)
