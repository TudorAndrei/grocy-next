"""Authenticated presentation contexts used by the native recipe forms."""

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from grocy.api.auth import AuthenticatedActor
from grocy.api.session import DbSession
from grocy.api.v2.schemas import (
    BarcodeRow,
    ConversionRow,
    ProductRow,
    QuantityUnitRow,
    RecipeRow,
    Row,
    UserField,
)
from grocy.domains.recipes.forms import recipe_form_context, recipe_ingredient_context

router = APIRouter(tags=["recipes"])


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
    # Values of user-defined fields, keyed by field name.
    values: dict[str, Any]


class IngredientEditor(BaseModel):
    recipe: RecipeRow
    position: RecipePositionRow | None
    products: list[ProductRow]
    barcodes: list[BarcodeRow]
    units: list[QuantityUnitRow]
    conversions: list[ConversionRow]
    barcode_lookup_plugin_name: str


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
