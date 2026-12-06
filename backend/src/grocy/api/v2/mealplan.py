"""Meal plan: the calendar, its sections, and meals booked from stock."""

from typing import Annotated, Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from grocy.api.auth import AuthenticatedActor, allowed
from grocy.api.session import DbSession
from grocy.api.v2.schemas import (
    ConversionRow,
    MealPlanSectionRow,
    ProductRow,
    QuantityUnitRow,
    RecipeRow,
    Row,
    SqlValue,
    StockBooking,
)
from grocy.compatibility.lessql import query_parameters
from grocy.core.actor import Actor
from grocy.domains.recipes import meals
from grocy.domains.recipes.calendar import mealplan_calendar
from grocy.domains.recipes.sections import mealplan_section_editor, mealplan_sections
from grocy.domains.shopping.service import DEFAULT_SHOPPING_LIST_ID

router = APIRouter(tags=["mealplan"])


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


class MealPlanEntryRow(Row):
    """A `meal_plan` row."""

    id: int
    day: str
    type: str


class MealPlanEvent(BaseModel):
    id: int
    title: str
    start: str
    date_format: str
    type: str
    recipe: RecipeRow | None
    entry: MealPlanEntryRow
    note_html: str
    # The payload of Grocy's stock product details, which the compatibility routes define.
    product_details: dict[str, Any] | None


class MealPlanCalendar(BaseModel):
    start: str
    days: SqlValue
    events: list[MealPlanEvent]
    recipes: list[RecipeRow]
    internal_recipes: list[RecipeRow]
    recipes_resolved: list[Row]
    products: list[ProductRow]
    units: list[QuantityUnitRow]
    conversions: list[ConversionRow]
    sections: list[MealPlanSectionRow]
    used_sections: list[MealPlanSectionRow]
    week_recipe: RecipeRow | None


class MealPlanSections(BaseModel):
    rows: list[MealPlanSectionRow]


class MealPlanSectionEditor(BaseModel):
    section: MealPlanSectionRow | None


@router.post("/meal-plan/{entry_id}/consume")
async def consume_meal(
    entry_id: int,
    actor: Annotated[Actor, allowed("RECIPES_MEALPLAN", "STOCK_CONSUME")],
    session: DbSession,
) -> MealConsumption:
    result = await meals.consume_meal(session, actor, entry_id)
    await session.commit()
    return MealConsumption.model_validate(result)


@router.post("/meal-plan/{entry_id}/shopping-list")
async def meal_shopping(
    entry_id: int,
    body: MealShoppingBody,
    actor: Annotated[Actor, allowed("RECIPES_MEALPLAN", "SHOPPINGLIST_ITEMS_ADD")],
    session: DbSession,
) -> MealShoppingResult:
    result = await meals.add_meal_to_shopping_list(session, entry_id, body.shopping_list_id)
    await session.commit()
    return MealShoppingResult.model_validate(result)


@router.get("/meal-plan/calendar")
async def calendar(
    request: Request, _actor: AuthenticatedActor, session: DbSession
) -> MealPlanCalendar:
    return MealPlanCalendar.model_validate(
        await mealplan_calendar(session, query_parameters(request.scope["query_string"]))
    )


@router.get("/mealplan-sections")
async def get_sections(_actor: AuthenticatedActor, session: DbSession) -> MealPlanSections:
    return MealPlanSections.model_validate({"rows": await mealplan_sections(session)})


@router.get("/mealplan-sections/editor")
async def get_section_editor(
    _actor: AuthenticatedActor, session: DbSession, section_id: int | None = None
) -> MealPlanSectionEditor:
    return MealPlanSectionEditor.model_validate(
        {"section": await mealplan_section_editor(session, section_id)}
    )
