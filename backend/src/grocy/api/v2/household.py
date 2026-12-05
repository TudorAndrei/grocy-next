"""Authenticated native household page reads with limited presentation fields."""

from fastapi import APIRouter, Request
from pydantic import BaseModel

from grocy.api.auth import AuthenticatedActor
from grocy.api.v2.schemas import Row, SqlValue, UserChoice
from grocy.compatibility.lessql import query_parameters
from grocy.core.auth import DbSession
from grocy.domains.household.service import HouseholdService

router = APIRouter(tags=["household"])


class JournalEntry(Row):
    """A `chores_log` or `battery_charge_cycles` row with its record and custom values."""

    id: int
    tracked_time: SqlValue
    record_id: SqlValue
    record_name: str | None
    track_date_only: SqlValue
    custom_values: dict[str, SqlValue]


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
        await household.journal("chore", query_parameters(request.scope["query_string"]))
    )


@router.get("/batteries/journal")
async def battery_journal(
    request: Request, _actor: AuthenticatedActor, session: DbSession
) -> HouseholdJournal:
    household = HouseholdService(session)
    return HouseholdJournal.model_validate(
        await household.journal("battery", query_parameters(request.scope["query_string"]))
    )
