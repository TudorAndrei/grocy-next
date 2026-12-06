from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field

from grocy.api.auth import AuthenticatedActor, CurrentActor
from grocy.api.filtered_body import FilteredBody, FilteredBodyRoute
from grocy.api.legacy_http import decode_route_arguments
from grocy.api.printing import code_response
from grocy.api.session import DbSession
from grocy.domains.codes import grocycode
from grocy.domains.recipes.presentation import (
    RecipeListItem,
    RecipeView,
    recipe_overview,
    recipe_view,
)
from grocy.domains.recipes.service import RecipesService

router = APIRouter(tags=["recipes"])
# These routes began in the Grocy router, which decodes each path argument once more.
_decoded = [Depends(decode_route_arguments)]


class RecipeShoppingBody(FilteredBody):
    excludedProductIds: list[int] = Field(default_factory=list)


class RecipeCreateBody(BaseModel):
    name: str
    description: str | None = None
    base_servings: Decimal = Field(default=Decimal("1"), gt=0)
    positions: list[dict[str, Any]] = Field(default_factory=list)


@router.get("/recipes/{recipe_id}/grocycode")
async def get_recipe_code(recipe_id: str, request: Request, _actor: AuthenticatedActor) -> Response:
    return await code_response(request, grocycode.encode(grocycode.RECIPE, recipe_id))


@router.get("/recipes/overview")
async def get_recipe_overview(
    _actor: AuthenticatedActor, session: DbSession
) -> list[RecipeListItem]:
    return await recipe_overview(session)


@router.get("/recipes/{recipe_id}/view")
async def get_recipe_view(
    recipe_id: int, _actor: AuthenticatedActor, session: DbSession
) -> RecipeView:
    return await recipe_view(session, recipe_id)


# The scaled recipe routes return the service dictionaries; typed models would change
# the published response schemas.
@router.get("/recipes/{recipe_id}/fulfillment", dependencies=_decoded)
async def scaled_recipe_fulfillment(
    recipe_id: int,
    _actor: CurrentActor,
    session: DbSession,
    servings: Annotated[Decimal | None, Query()] = None,
) -> dict[str, Any]:
    return await RecipesService(session).fulfillment(recipe_id, servings=servings)


@router.post("/recipes/{recipe_id}/consume", status_code=204, dependencies=_decoded)
async def scaled_recipe_consume(
    recipe_id: int,
    actor: CurrentActor,
    session: DbSession,
    servings: Annotated[Decimal | None, Query()] = None,
) -> Response:
    await RecipesService(session).consume(actor, recipe_id, servings=servings)
    await session.commit()
    return Response(status_code=204)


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


router.add_api_route(
    "/recipes/{recipe_id}/add-not-fulfilled-products-to-shoppinglist",
    scaled_recipe_add_missing,
    methods=["POST"],
    status_code=204,
    dependencies=_decoded,
    route_class_override=FilteredBodyRoute,
)


@router.post("/recipes")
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
