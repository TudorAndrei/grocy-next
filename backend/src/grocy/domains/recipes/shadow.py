"""Meal plan shadow recipes: one hidden recipe per meal plan recipe entry.

Grocy's `meal_plan` triggers (db/migrations/pinned/grocy_4_5_0_schema.json; migration
0021 repairs missing ones) name them `<day>#<meal_plan.id>`, as described by
RecipesService::RECIPE_TYPE_MEALPLAN_SHADOW.
"""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from grocy.db import rows as db

SHADOW_RECIPE_TYPE = "mealplan-shadow"


def shadow_meal_id(recipe_name: str) -> str:
    """The meal plan entry id in a shadow recipe name, as Grocy's explode('#')[1] reads it."""
    return recipe_name.split("#")[1]


async def shadow_meal(session: AsyncSession, recipe_name: str) -> dict[str, Any] | None:
    """The meal plan entry of a shadow recipe; it names the source recipe and its servings."""
    return await db.row(
        session, "SELECT * FROM meal_plan WHERE id=:id", {"id": shadow_meal_id(recipe_name)}
    )
