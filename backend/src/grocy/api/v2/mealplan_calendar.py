"""Authenticated presentation context for the native meal-plan calendar."""

from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel

from grocy.api.auth import AuthenticatedActor
from grocy.api.session import DbSession
from grocy.api.v2.schemas import (
    ConversionRow,
    MealPlanSectionRow,
    ProductRow,
    QuantityUnitRow,
    RecipeRow,
    Row,
    SqlValue,
)
from grocy.compatibility.lessql import query_parameters
from grocy.domains.recipes.calendar import mealplan_calendar

router = APIRouter(tags=["mealplan"])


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


@router.get("/meal-plan/calendar")
async def calendar(
    request: Request, _actor: AuthenticatedActor, session: DbSession
) -> MealPlanCalendar:
    return MealPlanCalendar.model_validate(
        await mealplan_calendar(session, query_parameters(request.scope["query_string"]))
    )
