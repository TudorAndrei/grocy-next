"""Native-page presentation reads for the battery overview."""

from fastapi import APIRouter
from pydantic import BaseModel

from grocy.api.auth import AuthenticatedActor
from grocy.api.session import DbSession
from grocy.api.v2.schemas import SqlValue
from grocy.domains.household.overview import batteries_overview

router = APIRouter(tags=["household"])


class BatteryOverviewRow(BaseModel):
    id: int
    name: str
    used_in: str | None
    charge_interval_days: int
    last_tracked_time: SqlValue
    next_estimated_charge_time: SqlValue
    due_type: str
    custom_values: dict[str, SqlValue]


class BatteryOverview(BaseModel):
    rows: list[BatteryOverviewRow]
    next_x_days: int


@router.get("/batteries/overview")
async def overview(actor: AuthenticatedActor, session: DbSession) -> BatteryOverview:
    return BatteryOverview.model_validate(await batteries_overview(session, actor.user_id))
