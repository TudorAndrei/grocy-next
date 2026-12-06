from fastapi import APIRouter
from pydantic import BaseModel, Field

from grocy.api.auth import CurrentActor
from grocy.api.session import DbSession
from grocy.api.v2.schemas import StockBooking
from grocy.core.errors import GrocyError, NotFoundError
from grocy.db.models.mealplan import MealPlanEntry
from grocy.domains.recipes import meals
from grocy.domains.recipes.service import RecipesService
from grocy.domains.shopping.service import DEFAULT_SHOPPING_LIST_ID

router = APIRouter(tags=["meal plan"])


class MealShoppingBody(BaseModel):
    shopping_list_id: int = Field(default=DEFAULT_SHOPPING_LIST_ID, gt=0)


class RecipeConsumption(BaseModel):
    recipe_id: int
    servings: float
    bookings: list[list[StockBooking]]


class MealWithoutStock(BaseModel):
    bookings: list[StockBooking]


class MealConsumption(BaseModel):
    entry_id: int
    done: bool
    # A recipe reports its bookings per ingredient, a product reports its own bookings,
    # and a note has none.
    result: RecipeConsumption | list[StockBooking] | MealWithoutStock


class MissingIngredient(BaseModel):
    product_id: int
    amount: float


class MealShoppingResult(BaseModel):
    recipe_id: int
    added: list[MissingIngredient]


@router.post("/meal-plan/{entry_id}/consume")
async def consume_meal(entry_id: int, actor: CurrentActor, session: DbSession) -> MealConsumption:
    result = await meals.consume_meal(session, actor, entry_id)
    await session.commit()
    return MealConsumption.model_validate(result)


@router.post("/meal-plan/{entry_id}/shopping-list")
async def meal_shopping(
    entry_id: int, body: MealShoppingBody, actor: CurrentActor, session: DbSession
) -> MealShoppingResult:
    actor.require("SHOPPINGLIST_ITEMS_ADD")
    entry = await session.get(MealPlanEntry, entry_id)
    if entry is None:
        raise NotFoundError("Meal plan entry not found")
    if entry.type != "recipe" or not entry.recipe_id:
        raise GrocyError("This meal has no recipe")
    result = await RecipesService(session).add_missing_to_shopping_list(
        entry.recipe_id, servings=entry.recipe_servings, shopping_list_id=body.shopping_list_id
    )
    await session.commit()
    return MealShoppingResult.model_validate(result)
