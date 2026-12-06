from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, Field

from grocy.api.auth import CurrentActor
from grocy.api.compatibility.input import CompatibilityBody, CompatibilityRoute, filtered_body
from grocy.api.locale import request_locale
from grocy.api.session import DbSession
from grocy.compatibility.lessql import query_parameters, query_rows
from grocy.compatibility.php import PhpJSONResponse, request_body
from grocy.core.errors import GrocyError
from grocy.domains.recipes.service import RecipesService
from grocy.domains.system.service import translator

router = APIRouter(tags=["recipes"], route_class=CompatibilityRoute)


class RecipeShoppingBody(CompatibilityBody):
    excludedProductIds: list[int] = Field(default_factory=list)


class RecipeCreateBody(BaseModel):
    name: str
    description: str | None = None
    base_servings: Decimal = Field(default=Decimal("1"), gt=0)
    positions: list[dict[str, Any]] = Field(default_factory=list)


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


@router.get("/api/v2/recipes/{recipe_id}/fulfillment")
async def scaled_recipe_fulfillment(
    recipe_id: int,
    _actor: CurrentActor,
    session: DbSession,
    servings: Annotated[Decimal | None, Query()] = None,
) -> dict[str, Any]:
    recipes = RecipesService(session)
    return await recipes.fulfillment(recipe_id, servings=servings)


@router.post("/api/v2/recipes/{recipe_id}/consume", status_code=204)
async def scaled_recipe_consume(
    recipe_id: int,
    actor: CurrentActor,
    session: DbSession,
    servings: Annotated[Decimal | None, Query()] = None,
) -> Response:
    await RecipesService(session).consume(actor, recipe_id, servings=servings)
    await session.commit()
    return Response(status_code=204)


@router.post(
    "/api/v2/recipes/{recipe_id}/add-not-fulfilled-products-to-shoppinglist", status_code=204
)
@filtered_body(null_status=None)
async def scaled_recipe_add_missing(
    recipe_id: int,
    _actor: CurrentActor,
    session: DbSession,
    body: RecipeShoppingBody | None = None,
    servings: Annotated[Decimal | None, Query()] = None,
) -> Response:
    await RecipesService(session).add_missing_to_shopping_list(
        recipe_id,
        servings=servings,
        excluded_product_ids=body.excludedProductIds if body else None,
    )
    await session.commit()
    return Response(status_code=204)


@router.post("/api/v2/recipes")
async def create_recipe(
    body: RecipeCreateBody,
    _actor: CurrentActor,
    session: DbSession,
) -> dict[str, Any]:
    recipes = RecipesService(session)
    recipe = await recipes.create(
        body.name,
        description=body.description,
        base_servings=body.base_servings,
        positions=body.positions,
    )
    await session.commit()
    return recipes.serialize(recipe)
