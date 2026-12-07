"""Grocycode images and stock entry labels for the web application."""

from fastapi import APIRouter, Request, Response

from grocy.api.auth import AuthenticatedActor
from grocy.api.downloads import downloadable
from grocy.api.printing import code_response, entry_paper_response
from grocy.api.session import DbSession
from grocy.domains.codes import grocycode
from grocy.domains.stock.entries import stock_entry_row

router = APIRouter(tags=["codes"])
# The web client saves a code image through a download link.
_stock_download = [downloadable("download=true", link_permission="STOCK")]


@router.get("/products/{product_id}/grocycode", dependencies=_stock_download)
async def product_code(product_id: str, request: Request, _actor: AuthenticatedActor) -> Response:
    return await code_response(request, grocycode.encode(grocycode.PRODUCT, product_id))


@router.get("/chores/{chore_id}/grocycode", dependencies=_stock_download)
async def chore_code(chore_id: str, request: Request, _actor: AuthenticatedActor) -> Response:
    return await code_response(request, grocycode.encode(grocycode.CHORE, chore_id))


@router.get("/batteries/{battery_id}/grocycode", dependencies=_stock_download)
async def battery_code(battery_id: str, request: Request, _actor: AuthenticatedActor) -> Response:
    return await code_response(request, grocycode.encode(grocycode.BATTERY, battery_id))


@router.get(
    "/recipes/{recipe_id}/grocycode",
    dependencies=[downloadable("download=true", link_permission="RECIPES")],
)
async def get_recipe_code(recipe_id: str, request: Request, _actor: AuthenticatedActor) -> Response:
    return await code_response(request, grocycode.encode(grocycode.RECIPE, recipe_id))


@router.get("/stock/entries/{entry_id}/grocycode", dependencies=_stock_download)
async def entry_code(
    entry_id: str, request: Request, _actor: AuthenticatedActor, session: DbSession
) -> Response:
    entry = await stock_entry_row(session, entry_id)
    return await code_response(request, grocycode.stock_entry(entry))


@router.get("/stock/entries/{entry_id}/label")
async def entry_paper_label(
    entry_id: str, request: Request, actor: AuthenticatedActor, session: DbSession
) -> Response:
    return await entry_paper_response(request, session, entry_id, actor.user_id)
