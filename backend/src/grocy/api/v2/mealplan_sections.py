"""Authenticated read contexts for native meal-plan section pages."""

from fastapi import APIRouter
from pydantic import BaseModel

from grocy.api.auth import AuthenticatedActor
from grocy.api.session import DbSession
from grocy.api.v2.schemas import MealPlanSectionRow
from grocy.domains.recipes.sections import mealplan_section_editor, mealplan_sections

router = APIRouter(tags=["mealplan"])


class MealPlanSections(BaseModel):
    rows: list[MealPlanSectionRow]


class MealPlanSectionEditor(BaseModel):
    section: MealPlanSectionRow | None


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
