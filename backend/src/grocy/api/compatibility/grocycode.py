"""Legacy code image downloads, generated without PHP."""

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import HTMLResponse

from grocy.api.auth import AuthenticatedActor
from grocy.api.printing import code_response, entry_paper_response
from grocy.api.session import DbSession
from grocy.core.request_context import legacy_page
from grocy.domains.codes import grocycode
from grocy.domains.stock.entries import stock_entry_row

router = APIRouter(tags=["codes"])


@router.api_route(
    "/recipe/{recipe_id}/grocycode",
    methods=["GET", "HEAD"],
    dependencies=[Depends(legacy_page)],
    include_in_schema=False,
)
async def recipe_code(recipe_id: str, request: Request, _actor: AuthenticatedActor) -> Response:
    return await code_response(request, grocycode.encode(grocycode.RECIPE, recipe_id))


@router.api_route(
    "/product/{product_id}/grocycode",
    methods=["GET", "HEAD"],
    dependencies=[Depends(legacy_page)],
    include_in_schema=False,
)
async def product_code(product_id: str, request: Request, _actor: AuthenticatedActor) -> Response:
    return await code_response(request, grocycode.encode(grocycode.PRODUCT, product_id))


@router.api_route(
    "/chore/{chore_id}/grocycode",
    methods=["GET", "HEAD"],
    dependencies=[Depends(legacy_page)],
    include_in_schema=False,
)
async def chore_code(chore_id: str, request: Request, _actor: AuthenticatedActor) -> Response:
    return await code_response(request, grocycode.encode(grocycode.CHORE, chore_id))


@router.api_route(
    "/battery/{battery_id}/grocycode",
    methods=["GET", "HEAD"],
    dependencies=[Depends(legacy_page)],
    include_in_schema=False,
)
async def battery_code(battery_id: str, request: Request, _actor: AuthenticatedActor) -> Response:
    return await code_response(request, grocycode.encode(grocycode.BATTERY, battery_id))


@router.api_route(
    "/stockentry/{entry_id}/grocycode",
    methods=["GET", "HEAD"],
    dependencies=[Depends(legacy_page)],
    include_in_schema=False,
)
async def entry_code(
    entry_id: str, request: Request, _actor: AuthenticatedActor, session: DbSession
) -> Response:
    entry = await stock_entry_row(session, entry_id)
    return await code_response(request, grocycode.stock_entry(entry))


@router.api_route(
    "/stockentry/{entry_id}/label",
    methods=["GET", "HEAD"],
    dependencies=[Depends(legacy_page)],
    include_in_schema=False,
)
async def entry_paper_label(
    entry_id: str, request: Request, actor: AuthenticatedActor, session: DbSession
) -> HTMLResponse:
    return await entry_paper_response(request, session, entry_id, actor.user_id)
