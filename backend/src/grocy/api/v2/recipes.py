"""Recipes: the list, the recipe view, the editors and scaled stock bookings."""

from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field

from grocy.api.auth import AuthenticatedActor, allowed
from grocy.api.filtered_body import FilteredBody, FilteredBodyRoute
from grocy.api.legacy_http import decode_route_arguments
from grocy.api.session import DbSession
from grocy.api.v2.schemas import (
    BarcodeRow,
    ConversionRow,
    FieldValues,
    ProductRow,
    QuantityUnitRow,
    RecipeRow,
    Row,
    UserField,
)
from grocy.core.actor import Actor
from grocy.domains.recipes.forms import recipe_form_context, recipe_ingredient_context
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


class RecipePositionRow(Row):
    """A `recipes_pos` row."""

    id: int
    recipe_id: int
    product_id: int


class RecipeEditorPosition(RecipePositionRow):
    note_html: str


class RecipeEditor(BaseModel):
    recipe: RecipeRow | None
    positions: list[RecipeEditorPosition]
    nestings: list[Row]
    recipes: list[RecipeRow]
    products: list[ProductRow]
    units: list[QuantityUnitRow]
    conversions: list[ConversionRow]
    fields: list[UserField]
    values: FieldValues


class IngredientEditor(BaseModel):
    recipe: RecipeRow
    position: RecipePositionRow | None
    products: list[ProductRow]
    barcodes: list[BarcodeRow]
    units: list[QuantityUnitRow]
    conversions: list[ConversionRow]
    barcode_lookup_plugin_name: str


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
    _actor: Annotated[Actor, allowed("RECIPES")],
    session: DbSession,
    servings: Annotated[Decimal | None, Query()] = None,
) -> dict[str, Any]:
    return await RecipesService(session).fulfillment(recipe_id, servings=servings)


@router.post("/recipes/{recipe_id}/consume", status_code=204, dependencies=_decoded)
async def scaled_recipe_consume(
    recipe_id: int,
    actor: Annotated[Actor, allowed("STOCK_CONSUME")],
    session: DbSession,
    servings: Annotated[Decimal | None, Query()] = None,
) -> Response:
    await RecipesService(session).consume(actor, recipe_id, servings=servings)
    await session.commit()
    return Response(status_code=204)


async def scaled_recipe_add_missing(
    recipe_id: int,
    _actor: Annotated[Actor, allowed("SHOPPINGLIST_ITEMS_ADD")],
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
    _actor: Annotated[Actor, allowed("RECIPES")],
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


@router.get("/recipes/editor")
async def get_recipe_editor(
    _actor: AuthenticatedActor, session: DbSession, recipe_id: int | None = None
) -> RecipeEditor:
    return RecipeEditor.model_validate(await recipe_form_context(session, recipe_id))


@router.get("/recipes/ingredient-editor")
async def get_ingredient_editor(
    recipe_id: int,
    _actor: AuthenticatedActor,
    session: DbSession,
    position_id: int | None = None,
) -> IngredientEditor:
    return IngredientEditor.model_validate(
        await recipe_ingredient_context(session, recipe_id, position_id)
    )
