from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field

from grocy.api.auth import AuthenticatedActor, allowed
from grocy.api.locale import request_locale
from grocy.api.session import DbSession
from grocy.api.v2.schemas import (
    FieldDefinition,
    FieldValues,
    IdName,
    ProductBarcodes,
    ProductChoice,
    QuantityUnit,
    StockBooking,
    UnitConversion,
)
from grocy.core.actor import Actor
from grocy.domains.shopping.pages import ShoppingPages
from grocy.domains.shopping.paper import ShoppingPaper
from grocy.domains.shopping.service import DEFAULT_SHOPPING_LIST_ID, ShoppingService

router = APIRouter(tags=["shopping"])


class ShoppingNotesDraft(BaseModel):
    html: str
    visible: bool


class ShoppingListSummary(BaseModel):
    id: int
    name: str
    description: str | None
    item_count: int


class ShoppingItemView(BaseModel):
    id: int
    product_id: int | None
    amount: float
    stock_amount: float
    display_factor: float
    note: str | None
    done: bool
    qu_id: int | None


class ShoppingListView(BaseModel):
    id: int
    name: str
    description: str | None
    items: list[ShoppingItemView]


class NativeShoppingContext(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    # The raw selector from the query string: a number, text or a nested array.
    list_id: Any
    list_: ShoppingListSummary | None = Field(alias="list")
    items: list[ShoppingItemView]
    lists: list[ShoppingListSummary]
    products: list[ProductChoice]
    units: list[QuantityUnit]
    notes_document: str


class ShoppingListEditor(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    list_: IdName | None = Field(alias="list")
    fields: list[FieldDefinition]
    values: FieldValues


class ShoppingItemRecord(BaseModel):
    id: int
    shopping_list_id: int
    product_id: int | None
    amount: float
    qu_id: int | None
    note: str | None


class ShoppingItemEditor(BaseModel):
    item: ShoppingItemRecord | None
    barcode_lookup_plugin_name: str
    lists: list[ShoppingListSummary]
    products: list[ProductChoice]
    units: list[QuantityUnit]
    barcodes: list[ProductBarcodes]
    conversions: list[UnitConversion]
    fields: list[FieldDefinition]
    values: FieldValues


class AddedShoppingItem(BaseModel):
    id: int
    product_id: int | None
    amount: float
    note: str | None
    done: bool
    qu_id: int | None


class ShoppingPurchase(BaseModel):
    purchased: bool
    bookings: list[StockBooking]


@router.get("/shopping-lists")
async def shopping_lists(
    _actor: AuthenticatedActor, session: DbSession
) -> list[ShoppingListSummary]:
    shopping = ShoppingService(session)
    return [ShoppingListSummary.model_validate(row) for row in await shopping.lists()]


@router.get("/shopping-lists/native-context")
async def native_shopping_context(
    request: Request, actor: AuthenticatedActor, session: DbSession
) -> NativeShoppingContext:
    pages = ShoppingPages(session)
    locale = await request_locale(request, session, actor.user_id)
    return NativeShoppingContext.model_validate(
        await pages.native_context(request.scope.get("query_string", b""), locale)
    )


async def _paper(
    selection: int | bytes,
    request: Request,
    actor: AuthenticatedActor,
    session: DbSession,
    *,
    header: bool,
    grouped: bool,
    layout: str,
    notes: tuple[str, bool] | None = None,
) -> HTMLResponse:
    """A list id, or the raw query string of Grocy's print page, as printable HTML."""
    locale = await request_locale(request, session, actor.user_id)
    return HTMLResponse(
        await ShoppingPaper(session).document(
            selection,
            actor.user_id,
            locale,
            header=header,
            grouped=grouped,
            layout=layout,
            base_url=str(request.base_url).rstrip("/"),
            notes=notes,
        )
    )


@router.get("/shopping-lists/native-print", response_class=HTMLResponse)
async def native_shopping_paper(
    request: Request,
    actor: AuthenticatedActor,
    session: DbSession,
    header: bool = True,
    grouped: bool = True,
    layout: str = "table",
) -> HTMLResponse:
    return await _paper(
        request.scope.get("query_string", b""),
        request,
        actor,
        session,
        header=header,
        grouped=grouped,
        layout=layout,
    )


@router.post("/shopping-lists/native-print", response_class=HTMLResponse)
async def native_shopping_paper_draft(
    body: ShoppingNotesDraft,
    request: Request,
    actor: AuthenticatedActor,
    session: DbSession,
    header: bool = True,
    grouped: bool = True,
    layout: str = "table",
) -> HTMLResponse:
    return await _paper(
        request.scope.get("query_string", b""),
        request,
        actor,
        session,
        header=header,
        grouped=grouped,
        layout=layout,
        notes=(body.html, body.visible),
    )


@router.get("/shopping-lists/editor")
async def shopping_list_editor(
    _actor: AuthenticatedActor, session: DbSession, list_id: int | None = None
) -> ShoppingListEditor:
    return ShoppingListEditor.model_validate(await ShoppingPages(session).editor(list_id))


@router.get("/shopping-lists/items/editor")
async def shopping_item_editor(
    _actor: AuthenticatedActor, session: DbSession, item_id: int | None = None
) -> ShoppingItemEditor:
    return ShoppingItemEditor.model_validate(await ShoppingPages(session).item_editor(item_id))


@router.get("/shopping-lists/{shopping_list_id}/print", response_class=HTMLResponse)
async def shopping_paper(
    shopping_list_id: int,
    request: Request,
    actor: AuthenticatedActor,
    session: DbSession,
    header: bool = True,
    grouped: bool = True,
    layout: str = "table",
) -> HTMLResponse:
    return await _paper(
        shopping_list_id,
        request,
        actor,
        session,
        header=header,
        grouped=grouped,
        layout=layout,
    )


@router.post("/shopping-lists/{shopping_list_id}/print", response_class=HTMLResponse)
async def shopping_paper_draft(
    shopping_list_id: int,
    body: ShoppingNotesDraft,
    request: Request,
    actor: AuthenticatedActor,
    session: DbSession,
    header: bool = True,
    grouped: bool = True,
    layout: str = "table",
) -> HTMLResponse:
    return await _paper(
        shopping_list_id,
        request,
        actor,
        session,
        header=header,
        grouped=grouped,
        layout=layout,
        notes=(body.html, body.visible),
    )


@router.get("/shopping-lists/{shopping_list_id}/notes/editor", response_class=HTMLResponse)
async def shopping_notes_editor(
    shopping_list_id: int,
    request: Request,
    actor: AuthenticatedActor,
    session: DbSession,
) -> HTMLResponse:
    locale = await request_locale(request, session, actor.user_id)
    return HTMLResponse(await ShoppingPages(session).notes_editor(shopping_list_id, locale))


class ShoppingAddBody(BaseModel):
    product_id: int
    amount: Decimal = Field(default=Decimal("1"), gt=0)
    note: str | None = None
    shopping_list_id: int = DEFAULT_SHOPPING_LIST_ID
    qu_id: int | None = None


@router.get("/shopping-lists/{shopping_list_id}")
async def get_shopping_list(
    shopping_list_id: int,
    _actor: AuthenticatedActor,
    session: DbSession,
) -> ShoppingListView:
    shopping = ShoppingService(session)
    return ShoppingListView.model_validate(await shopping.get_list(shopping_list_id))


@router.post("/shopping-lists/items")
async def add_shopping_item(
    body: ShoppingAddBody,
    actor: Annotated[Actor, allowed("SHOPPINGLIST", "SHOPPINGLIST_ITEMS_ADD")],
    session: DbSession,
) -> AddedShoppingItem:
    shopping = ShoppingService(session)
    item = await shopping.add_item(
        body.product_id,
        body.amount,
        shopping_list_id=body.shopping_list_id,
        note=body.note,
        qu_id=body.qu_id,
    )
    await session.commit()
    return AddedShoppingItem.model_validate(item)


@router.post("/shopping-lists/{shopping_list_id}/items/{item_id}/purchase")
async def purchase_shopping_item(
    shopping_list_id: int,
    item_id: int,
    actor: Annotated[Actor, allowed("STOCK_PURCHASE", "SHOPPINGLIST_ITEMS_DELETE")],
    session: DbSession,
) -> ShoppingPurchase:
    shopping = ShoppingService(session)
    result = await shopping.purchase_item(actor, shopping_list_id, item_id)
    await session.commit()
    return ShoppingPurchase.model_validate(result)
