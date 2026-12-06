"""The pinned product list and form choices."""

from typing import Any, Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel
from sqlalchemy import text

from grocy.api.auth import AuthenticatedActor
from grocy.api.locale import request_locale
from grocy.api.v2.schemas import (
    IdName,
    NamedRow,
    ProductRow,
    QuantityUnitRow,
    Row,
    SqlValue,
    UserField,
    UserFieldValue,
)
from grocy.core.auth import DbSession
from grocy.domains.catalog import product_form
from grocy.domains.catalog.product_master import products_master_context

router = APIRouter(tags=["products"])


class ProductListItem(BaseModel):
    id: int
    name: str
    active: int
    picture_file_name: str | None
    location_id: int | None
    min_stock_amount: SqlValue
    qu_id_purchase: int
    qu_id_stock: int
    product_group_id: int | None
    shopping_location_id: int | None


class ProductsContext(BaseModel):
    products: list[ProductListItem]
    locations: list[IdName]
    quantity_units: list[IdName]
    product_groups: list[IdName]
    shopping_locations: list[IdName]
    userfields: list[UserField]
    userfield_values: list[UserFieldValue]
    # The user settings and the client configuration are open-ended key maps.
    user_settings: dict[str, Any]
    config: dict[str, Any]
    locale: str


class ProductRecord(Row):
    """A `products` row; an edited product also carries its custom values under `userfields`."""

    id: int
    name: str
    userfields: dict[str, Any] | None = None


class NativeEditorReferences(BaseModel):
    locations: list[NamedRow]
    quantity_units: list[QuantityUnitRow]
    shopping_locations: list[NamedRow]
    product_groups: list[NamedRow]
    products: list[ProductRow]


class NativeEditorConversion(BaseModel):
    from_qu_id: int
    to_qu_id: int
    factor: SqlValue


class NativeEditorOptions(BaseModel):
    references: dict[str, list[int]]
    parent_disabled: bool
    conversions: list[NativeEditorConversion]


class NativeProductEditor(BaseModel):
    mode: Literal["edit", "create"]
    product: ProductRecord | None
    references: NativeEditorReferences
    options: NativeEditorOptions
    fields: list[UserField]
    user_settings: dict[str, Any]
    config: dict[str, Any]
    locale: str


@router.get("/products/context")
async def products_context(
    request: Request, actor: AuthenticatedActor, session: DbSession
) -> ProductsContext:
    return ProductsContext.model_validate(
        await products_master_context(
            session,
            actor.user_id,
            request.scope.get("query_string", b""),
            await request_locale(request, session, actor.user_id),
        )
    )


@router.get("/products/native-editor")
async def get_native_product_editor(
    row: str, request: Request, actor: AuthenticatedActor, session: DbSession
) -> NativeProductEditor:
    return NativeProductEditor.model_validate(
        await product_form.native_product_editor(
            session, row, actor.user_id, await request_locale(request, session, actor.user_id)
        )
    )


class ResolvedUnit(BaseModel):
    id: int
    name: str | None
    name_plural: str | None
    plural_forms: str | None


class ResolvedConversion(BaseModel):
    id: int
    from_qu_id: int | None
    to_qu_id: int | None
    factor: str | None


class ResolvedProduct(BaseModel):
    id: int
    name: str | None


class ResolvedConversions(BaseModel):
    product: ResolvedProduct | None
    units: list[ResolvedUnit]
    rows: list[ResolvedConversion]


@router.get("/quantity-unit-conversions/resolved")
async def resolved_conversions(
    _actor: AuthenticatedActor, session: DbSession, product: str | None = None
) -> ResolvedConversions:
    selected = None
    if product is not None:
        row = (
            (
                await session.execute(
                    text("SELECT id,name FROM products WHERE id=:id"), {"id": product}
                )
            )
            .mappings()
            .first()
        )
        if row is not None:
            selected = ResolvedProduct(**row)
    # The native page falls back to the global cache when the product lookup is empty.
    where = "product_id=:id" if selected is not None else "product_id IS NULL"
    rows = await session.execute(
        text(
            "SELECT id,from_qu_id,to_qu_id,factor "
            f"FROM cache__quantity_unit_conversions_resolved WHERE {where}"
        ),
        {"id": selected.id} if selected is not None else {},
    )
    units = await session.execute(
        text(
            "SELECT id,name,name_plural,plural_forms FROM quantity_units "
            "WHERE active=1 ORDER BY name COLLATE NOCASE"
        )
    )
    return ResolvedConversions(
        product=selected,
        rows=[ResolvedConversion(**row) for row in rows.mappings()],
        units=[ResolvedUnit(**row) for row in units.mappings()],
    )


class ProductFormConversion(BaseModel):
    from_qu_id: int
    to_qu_id: int
    factor: float


class ProductFormOptions(BaseModel):
    references: dict[str, list[int]]
    parent_disabled: bool
    conversions: list[ProductFormConversion]


@router.get("/products/form-options")
async def product_form_options(
    _actor: AuthenticatedActor,
    session: DbSession,
    product_id: int | None = None,
) -> ProductFormOptions:
    return ProductFormOptions.model_validate(
        await product_form.product_form_options(session, product_id)
    )
