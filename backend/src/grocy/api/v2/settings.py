"""Bulk setting operations and authenticated native settings choice reads."""

import json
import math
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Response
from pydantic import BaseModel
from sqlalchemy import select, text

from grocy.api.auth import AuthenticatedActor, CurrentActor
from grocy.api.session import DbSession
from grocy.api.v2.schemas import IdName
from grocy.core.config import get_settings
from grocy.core.errors import GrocyError
from grocy.db.models.settings import UserSetting

router = APIRouter(tags=["settings"])


def _setting_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, float):
        if not math.isfinite(value):
            raise GrocyError("A setting number must be finite")
        return format(value, ".14g")
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return str(value)


# Setting keys are chosen by the client and stored as text, so both the body and the
# complete settings map are open-ended by design.
@router.put("/user/settings")
async def put_user_settings(
    body: dict[str, Any], actor: CurrentActor, session: DbSession
) -> dict[str, Any]:
    stmt = select(UserSetting).where(UserSetting.user_id == actor.user_id)
    existing = {row.key: row for row in (await session.execute(stmt)).scalars().all()}
    for key, value in body.items():
        text = _setting_text(value)
        row = existing.get(key)
        if row is None:
            row = UserSetting(user_id=actor.user_id, key=key, value=text)
            existing[key] = row
            session.add(row)
        else:
            row.value = text
            row.row_updated_timestamp = datetime.now()
    await session.commit()
    return {
        **get_settings().user_defaults(),
        **{row.key: row.value for row in existing.values()},
    }


@router.delete("/user/settings", status_code=204)
async def delete_user_settings(actor: CurrentActor, session: DbSession) -> Response:
    stmt = select(UserSetting).where(UserSetting.user_id == actor.user_id)
    for row in (await session.execute(stmt)).scalars().all():
        await session.delete(row)
    await session.commit()
    return Response(status_code=204)


class StockSettingsContext(BaseModel):
    locations: list[IdName]
    quantity_units: list[IdName]
    product_groups: list[IdName]


class ShoppingSettingsContext(BaseModel):
    shopping_lists: list[IdName]


@router.get("/settings/stock-context")
async def stock_settings_context(
    _actor: AuthenticatedActor, session: DbSession
) -> StockSettingsContext:
    choices = {}
    for key, statement in (
        ("locations", "SELECT id,name FROM locations WHERE active=1 ORDER BY name COLLATE NOCASE"),
        (
            "quantity_units",
            "SELECT id,name FROM quantity_units WHERE active=1 ORDER BY name COLLATE NOCASE",
        ),
        (
            "product_groups",
            "SELECT id,name FROM product_groups WHERE active=1 ORDER BY name COLLATE NOCASE",
        ),
    ):
        result = await session.execute(text(statement))
        choices[key] = [dict(row) for row in result.mappings()]
    return StockSettingsContext(**choices)


@router.get("/settings/shopping-context")
async def shopping_settings_context(
    _actor: AuthenticatedActor, session: DbSession
) -> ShoppingSettingsContext:
    result = await session.execute(
        text("SELECT id,name FROM shopping_lists ORDER BY name COLLATE NOCASE")
    )
    return ShoppingSettingsContext(shopping_lists=[dict(row) for row in result.mappings()])
