"""Presentation context of the pinned chores overview, separate from native writes."""

from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from grocy.compatibility.php import coerced_int, php_string
from grocy.compatibility.sanitizer import render_html
from grocy.core.actor import Actor
from grocy.core.php_values import empty
from grocy.core.time import server_timezone
from grocy.domains.custom_data import service as custom_data
from grocy.domains.household.due import due_type
from grocy.domains.household.service import HouseholdService
from grocy.domains.users import settings as user_settings


async def chores_overview(session: AsyncSession, actor: Actor) -> dict[str, Any]:
    household = HouseholdService(session)
    rows = await household.current_chores({})
    days = (
        coerced_int(
            php_string(await user_settings.setting(session, actor.user_id, "chores_due_soon_days"))
        )
        or 0
    )
    now = datetime.now(server_timezone())
    masters = (
        (
            await session.execute(
                text(
                    "SELECT id,name,period_type,track_date_only FROM chores "
                    "ORDER BY name COLLATE NOCASE"
                )
            )
        )
        .mappings()
        .all()
    )
    by_id = {row["id"]: row for row in masters}
    values = await custom_data.values_by_object(session, "chores")
    for row in rows:
        master = by_id.get(row["chore_id"])
        row["name"] = master["name"] if master else None
        row["period_type"] = master["period_type"] if master else None
        date = row["next_estimated_execution_time"]
        row["due_type"] = "" if empty(date) else due_type(php_string(date), now, days)
        row["custom_values"] = values.saved(row["chore_id"])
        # The page only needs these safe names, never the raw users table.
        row.pop("next_execution_assigned_user", None)
    return {
        "rows": rows,
        "users": [
            {name: user[name] for name in ("id", "username", "display_name")}
            for user in await household.users()
        ],
        "next_x_days": days,
        "current_user_id": actor.user_id,
    }


async def batteries_overview(session: AsyncSession, user_id: int) -> dict[str, Any]:
    """The initial rows and due state of the batteries overview page."""
    current = await HouseholdService(session).current_batteries({})
    raw_days = await user_settings.setting(session, user_id, "batteries_due_soon_days")
    days = coerced_int(php_string(raw_days)) or 0
    now = datetime.now(server_timezone())
    values = await custom_data.values_by_object(session, "batteries")
    rows = []
    for entry in current:
        battery = entry["battery"]
        if battery is None:
            continue
        date = entry["next_estimated_charge_time"]
        rows.append(
            {
                "id": entry["battery_id"],
                "name": battery["name"],
                "used_in": battery["used_in"],
                "charge_interval_days": battery["charge_interval_days"],
                "last_tracked_time": entry["last_tracked_time"],
                "next_estimated_charge_time": date,
                # A never charged battery has no date; Grocy compares null as "" (overdue).
                "due_type": due_type(php_string(date), now, days)
                if battery["charge_interval_days"] > 0
                else "",
                "custom_values": values.saved(entry["battery_id"]),
            }
        )
    return {"rows": rows, "next_x_days": days}


async def chore_card(session: AsyncSession, chore_id: int) -> dict[str, Any]:
    """The chore details with the description as HTML, one line break per text line."""
    details = await HouseholdService(session).chore_details(chore_id)
    description = details["chore"]["description"] or ""
    details["description_html"] = render_html(
        description.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "<br>\n")
    )
    return details
