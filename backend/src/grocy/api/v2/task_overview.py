"""Authenticated, limited presentation reads for the native tasks page."""

from fastapi import APIRouter, Request
from pydantic import BaseModel

from grocy.api.auth import AuthenticatedActor
from grocy.api.session import DbSession
from grocy.api.v2.schemas import IdName, SqlValue
from grocy.compatibility.lessql import query_parameters
from grocy.domains.household.task_overview import task_overview

router = APIRouter(tags=["household"])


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
    custom_values: dict[str, SqlValue]


class TaskOverview(BaseModel):
    rows: list[TaskRow]
    categories: list[IdName]
    next_days: SqlValue
    include_done: bool


@router.get("/tasks/overview")
async def tasks_page(
    request: Request, actor: AuthenticatedActor, session: DbSession
) -> TaskOverview:
    # Native TasksController has no domain-read grant; mutation APIs enforce their own permissions.
    return TaskOverview.model_validate(
        await task_overview(session, actor.user_id, query_parameters(request.scope["query_string"]))
    )
