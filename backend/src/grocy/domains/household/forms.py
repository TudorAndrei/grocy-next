"""Editor contexts of the household forms."""

from datetime import datetime
from typing import Any, Literal

from sqlalchemy.ext.asyncio import AsyncSession

from grocy.core.time import server_timestamp, server_timezone
from grocy.db import rows as db
from grocy.domains.catalog.objects import GenericObjectsService
from grocy.domains.household.service import HouseholdService
from grocy.domains.products import lookups


def _initial_start_date(start: Any) -> str:
    timezone = server_timezone()
    try:
        parsed = datetime.fromisoformat(start) if start else datetime.fromtimestamp(0, timezone)
    except ValueError:
        parsed = datetime.fromtimestamp(0, timezone)
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone)
    return parsed.strftime("%Y-%m-%d %H:%M:%S")


async def chore_editor(session: AsyncSession, chore_id: int | Literal["new"]) -> dict[str, Any]:
    objects = GenericObjectsService(session)
    chore = None if chore_id == "new" else await objects.read_objects("chores", str(chore_id))
    history = False
    initial_start_date = server_timestamp()
    if isinstance(chore, dict):
        history = bool(
            await db.value(
                session, "SELECT 1 FROM chores_log WHERE chore_id=:id LIMIT 1", {"id": chore_id}
            )
        )
        initial_start_date = _initial_start_date(chore.get("start_date"))
    products = await db.rows(
        session,
        "SELECT p.id,p.name,q.name AS stock_unit_name FROM products p "
        "LEFT JOIN quantity_units q ON q.id=p.qu_id_stock ORDER BY p.name COLLATE NOCASE",
    )
    return {
        "chore": chore,
        "has_history": history,
        "initial_start_date": initial_start_date,
        "users": [
            {name: user[name] for name in ("id", "username", "display_name")}
            for user in await HouseholdService(session).users()
        ],
        "products": products,
    }


async def task_form_context(session: AsyncSession, user_id: int) -> dict[str, Any]:
    return {
        "users": await HouseholdService(session).tracking_users(),
        "categories": await lookups.active_choices(session, "task_categories"),
        "current_user_id": user_id,
    }
