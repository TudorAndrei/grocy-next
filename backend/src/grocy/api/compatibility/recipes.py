from typing import Any

from fastapi import APIRouter, Request, Response

from grocy.api.auth import CurrentActor
from grocy.api.locale import request_locale
from grocy.api.session import DbSession
from grocy.compatibility.lessql import query_parameters, query_rows
from grocy.compatibility.php import PhpJSONResponse, request_body
from grocy.core.errors import GrocyError
from grocy.domains.recipes.service import RecipesService
from grocy.domains.system.localization import translator

router = APIRouter(tags=["recipes"])


@router.get("/api/recipes/fulfillment")
async def recipes_fulfillment(
    request: Request, _actor: CurrentActor, session: DbSession
) -> Response:
    return PhpJSONResponse(
        await query_rows(
            session,
            "recipes_resolved",
            query_parameters(request.scope["query_string"]),
            caught=True,
        )
    )


@router.get("/api/recipes/{recipe_id}/fulfillment")
async def recipe_fulfillment(
    recipe_id: str,
    _actor: CurrentActor,
    session: DbSession,
) -> Response:
    rows = await query_rows(
        session, "recipes_resolved", {}, where="recipe_id = ?", bindings=(recipe_id,), caught=True
    )
    if not rows:
        raise GrocyError("Recipe does not exist", code=None)
    return PhpJSONResponse(rows[0])


@router.post("/api/recipes/{recipe_id}/consume", status_code=204)
async def recipe_consume(
    recipe_id: str,
    actor: CurrentActor,
    session: DbSession,
) -> Response:
    await RecipesService(session).consume_resolved(actor, recipe_id)
    await session.commit()
    return Response(status_code=204)


@router.post("/api/recipes/{recipe_id}/add-not-fulfilled-products-to-shoppinglist", status_code=204)
async def recipe_add_missing(
    recipe_id: str,
    request: Request,
    _actor: CurrentActor,
    session: DbSession,
) -> Response:
    values = await request_body(request)
    excluded = values.get("excludedProductIds") if values is not None else None
    await RecipesService(session).add_missing_resolved(recipe_id, excluded)
    return Response(status_code=204)


@router.post("/api/recipes/{recipe_id}/copy")
async def recipe_copy(
    recipe_id: str, request: Request, actor: CurrentActor, session: DbSession
) -> dict[str, Any]:
    locale = await request_locale(request, session, actor.user_id)
    created = await RecipesService(session).copy(recipe_id, translator(locale)("Copy of %s"))
    await session.commit()
    return {"created_object_id": created}
