"""Bulk setting writes and the choices of the native settings pages."""

from typing import Any

from fastapi import APIRouter, Response
from pydantic import BaseModel

from grocy.api.auth import AuthenticatedActor, CurrentActor
from grocy.api.session import DbSession
from grocy.api.v2.schemas import IdName
from grocy.domains.products import lookups
from grocy.domains.shopping.service import ShoppingService
from grocy.domains.users import settings as user_settings

router = APIRouter(tags=["settings"])


class StockSettingsContext(BaseModel):
    locations: list[IdName]
    quantity_units: list[IdName]
    product_groups: list[IdName]


class ShoppingSettingsContext(BaseModel):
    shopping_lists: list[IdName]


# Setting keys are chosen by the client and stored as text, so both the body and the
# complete settings map are open-ended by design.
@router.put("/user/settings")
async def put_user_settings(
    body: dict[str, Any], actor: CurrentActor, session: DbSession
) -> dict[str, Any]:
    saved = await user_settings.save_settings(session, actor.user_id, body)
    await session.commit()
    return saved


@router.delete("/user/settings", status_code=204)
async def delete_user_settings(actor: CurrentActor, session: DbSession) -> Response:
    await user_settings.delete_settings(session, actor.user_id)
    await session.commit()
    return Response(status_code=204)


@router.get("/settings/stock-context")
async def stock_settings_context(
    _actor: AuthenticatedActor, session: DbSession
) -> StockSettingsContext:
    return StockSettingsContext.model_validate(
        {
            table: await lookups.active_choices(session, table)
            for table in ("locations", "quantity_units", "product_groups")
        }
    )


@router.get("/settings/shopping-context")
async def shopping_settings_context(
    _actor: AuthenticatedActor, session: DbSession
) -> ShoppingSettingsContext:
    return ShoppingSettingsContext.model_validate(
        {"shopping_lists": await ShoppingService(session).list_choices()}
    )
