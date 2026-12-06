"""Authenticated native-page reads for the chores overview and its card."""

from fastapi import APIRouter
from pydantic import BaseModel

from grocy.api.auth import AuthenticatedActor
from grocy.api.session import DbSession
from grocy.api.v2.schemas import Row, SqlValue, UserChoice, UserRow
from grocy.compatibility.sanitizer import render_html
from grocy.domains.household.overview import chores_overview
from grocy.domains.household.service import HouseholdService

router = APIRouter(tags=["household"])


class ChoreOverviewRow(Row):
    """A `chores_current` row with the chore's name, period type and custom values."""

    chore_id: int
    name: str | None
    period_type: str | None
    due_type: str
    custom_values: dict[str, SqlValue]


class ChoreOverview(BaseModel):
    rows: list[ChoreOverviewRow]
    users: list[UserChoice]
    next_x_days: int
    current_user_id: int


class ChoreRecord(Row):
    """A `chores` row."""

    id: int
    name: str
    description: str | None


class ChoreCard(BaseModel):
    chore: ChoreRecord
    last_tracked: SqlValue
    tracked_count: SqlValue
    last_done_by: UserRow | None
    next_estimated_execution_time: SqlValue
    next_execution_assigned_user: UserRow | None
    average_execution_frequency_hours: SqlValue
    description_html: str


@router.get("/chores/overview")
async def overview(actor: AuthenticatedActor, session: DbSession) -> ChoreOverview:
    return ChoreOverview.model_validate(await chores_overview(session, actor))


@router.get("/chores/{chore_id}/card")
async def card(chore_id: int, _actor: AuthenticatedActor, session: DbSession) -> ChoreCard:
    household = HouseholdService(session)
    details = await household.chore_details(chore_id)
    description = details["chore"]["description"] or ""
    details["description_html"] = render_html(
        description.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "<br>\n")
    )
    return ChoreCard.model_validate(details)
