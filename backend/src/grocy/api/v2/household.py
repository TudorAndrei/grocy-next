"""Household pages: chores, batteries and tasks."""

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel

from grocy.api.auth import AuthenticatedActor
from grocy.api.session import DbSession
from grocy.api.v2.schemas import CustomValues, IdName, Row, SqlValue, UserChoice, UserRow
from grocy.compatibility.lessql import query_parameters
from grocy.domains.household import forms
from grocy.domains.household.overview import batteries_overview, chore_card, chores_overview
from grocy.domains.household.service import HouseholdService
from grocy.domains.household.task_overview import task_overview

router = APIRouter(tags=["household"])


class BatteryOverviewRow(BaseModel):
    id: int
    name: str
    used_in: str | None
    charge_interval_days: int
    last_tracked_time: SqlValue
    next_estimated_charge_time: SqlValue
    due_type: str
    custom_values: CustomValues


class BatteryOverview(BaseModel):
    rows: list[BatteryOverviewRow]
    next_x_days: int


class ChoreOverviewRow(Row):
    """A `chores_current` row with the chore's name, period type and custom values."""

    chore_id: int
    name: str | None
    period_type: str | None
    due_type: str
    custom_values: CustomValues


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


class ChoreFormRecord(Row):
    """A `chores` row with its custom values under `userfields`."""

    id: int
    name: str


class ChoreFormProduct(BaseModel):
    id: int
    name: str
    stock_unit_name: str | None


class ChoreEditor(BaseModel):
    chore: ChoreFormRecord | None
    has_history: bool
    initial_start_date: str
    users: list[UserChoice]
    products: list[ChoreFormProduct]


class JournalEntry(Row):
    """A `chores_log` or `battery_charge_cycles` row with its record and custom values."""

    id: int
    tracked_time: SqlValue
    record_id: SqlValue
    record_name: str | None
    track_date_only: SqlValue
    custom_values: CustomValues


class JournalRecord(BaseModel):
    id: int
    name: str
    track_date_only: SqlValue


class HouseholdJournal(BaseModel):
    rows: list[JournalEntry]
    records: list[JournalRecord]
    users: list[UserChoice]
    months: str
    selected_id: int | None


class TaskRow(BaseModel):
    id: int
    name: str
    due_date: str | None
    done: SqlValue
    due_type: str
    category_id: SqlValue
    has_category: bool
    category_name: str | None
    assigned_to_user_id: SqlValue
    assigned_name: str | None
    custom_values: CustomValues


class TaskOverview(BaseModel):
    rows: list[TaskRow]
    categories: list[IdName]
    next_days: SqlValue
    include_done: bool


class TaskFormContext(BaseModel):
    users: list[UserChoice]
    categories: list[IdName]
    current_user_id: int


# Both overview routes keep the operation name "overview" from their former modules.
@router.get("/batteries/overview", name="overview")
async def battery_overview(actor: AuthenticatedActor, session: DbSession) -> BatteryOverview:
    return BatteryOverview.model_validate(await batteries_overview(session, actor.user_id))


@router.get("/chores/overview", name="overview")
async def chore_overview(actor: AuthenticatedActor, session: DbSession) -> ChoreOverview:
    return ChoreOverview.model_validate(await chores_overview(session, actor))


@router.get("/chores/{chore_id}/card")
async def card(chore_id: int, _actor: AuthenticatedActor, session: DbSession) -> ChoreCard:
    return ChoreCard.model_validate(await chore_card(session, chore_id))


@router.get("/tasks/overview")
async def tasks_page(
    request: Request, actor: AuthenticatedActor, session: DbSession
) -> TaskOverview:
    # Native TasksController has no domain-read grant; mutation APIs enforce their own permissions.
    return TaskOverview.model_validate(
        await task_overview(session, actor.user_id, query_parameters(request.scope["query_string"]))
    )


@router.get("/chores/tracking/users")
async def chore_tracking_users(_actor: AuthenticatedActor, session: DbSession) -> list[UserChoice]:
    household = HouseholdService(session)
    return [UserChoice.model_validate(row) for row in await household.tracking_users()]


@router.get("/chores/journal")
async def chore_journal(
    request: Request, _actor: AuthenticatedActor, session: DbSession
) -> HouseholdJournal:
    household = HouseholdService(session)
    return HouseholdJournal.model_validate(
        await household.chore_journal(query_parameters(request.scope["query_string"]))
    )


@router.get("/batteries/journal")
async def battery_journal(
    request: Request, _actor: AuthenticatedActor, session: DbSession
) -> HouseholdJournal:
    household = HouseholdService(session)
    return HouseholdJournal.model_validate(
        await household.battery_journal(query_parameters(request.scope["query_string"]))
    )


@router.get("/chores/{chore_id}/editor")
async def chore_editor(
    chore_id: int | Literal["new"],
    _actor: AuthenticatedActor,
    session: DbSession,
) -> ChoreEditor:
    return ChoreEditor.model_validate(await forms.chore_editor(session, chore_id))


@router.get("/tasks/form-context")
async def task_form_context(actor: AuthenticatedActor, session: DbSession) -> TaskFormContext:
    return TaskFormContext.model_validate(await forms.task_form_context(session, actor.user_id))
