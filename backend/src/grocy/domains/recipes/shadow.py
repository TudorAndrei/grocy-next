"""Meal plan shadow recipes: one hidden recipe per meal plan recipe entry.

Grocy's `meal_plan` triggers (db/migrations/pinned/grocy_4_5_0_schema.json; migration
0021 repairs missing ones) name them `<day>#<meal_plan.id>`, as described by
RecipesService::RECIPE_TYPE_MEALPLAN_SHADOW.
"""

SHADOW_RECIPE_TYPE = "mealplan-shadow"


def shadow_meal_id(recipe_name: str) -> str:
    """The meal plan entry id in a shadow recipe name, as Grocy's explode('#')[1] reads it."""
    return recipe_name.split("#")[1]
