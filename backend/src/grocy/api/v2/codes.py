"""Code image reads for the web application."""

from fastapi import APIRouter, Request, Response

from grocy.api.auth import AuthenticatedActor
from grocy.api.printing import code_response, entry_paper_response
from grocy.api.session import DbSession
from grocy.domains.codes import grocycode
from grocy.domains.stock.entries import stock_entry_row

router = APIRouter(tags=["codes"])


@router.get("/products/{product_id}/grocycode")
async def product_code(product_id: str, request: Request, _actor: AuthenticatedActor) -> Response:
    return await code_response(request, grocycode.encode(grocycode.PRODUCT, product_id))


@router.get("/chores/{chore_id}/grocycode")
async def chore_code(chore_id: str, request: Request, _actor: AuthenticatedActor) -> Response:
    return await code_response(request, grocycode.encode(grocycode.CHORE, chore_id))


@router.get("/batteries/{battery_id}/grocycode")
async def battery_code(battery_id: str, request: Request, _actor: AuthenticatedActor) -> Response:
    return await code_response(request, grocycode.encode(grocycode.BATTERY, battery_id))


@router.get("/stock/entries/{entry_id}/grocycode")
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
