from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from grocy.api.auth import AuthenticatedActor, CurrentActor
from grocy.api.v2.schemas import (
    FieldDefinition,
    IdName,
    ProductBarcodes,
    ProductChoice,
    QuantityUnit,
    StockBooking,
    UnitConversion,
)
from grocy.core.auth import DbSession
from grocy.core.errors import NotFoundError
from grocy.db.models.shopping import ShoppingList
from grocy.domains.shopping.paper import ShoppingPaper
from grocy.domains.shopping.service import ShoppingService, notes_editor
from grocy.domains.system.service import SystemService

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
    # Values of user-defined fields, keyed by field name.
    values: dict[str, Any]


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
    values: dict[str, Any]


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
    shopping = ShoppingService(session)
    locale = await SystemService(session).locale(
        actor.user_id, ",".join(request.headers.getlist("accept-language"))
    )
    return NativeShoppingContext.model_validate(
        await shopping.native_context(request.scope.get("query_string", b""), locale)
    )


async def _native_shopping_paper(
    request: Request,
    actor: AuthenticatedActor,
    session: DbSession,
    *,
    header: bool,
    grouped: bool,
    layout: str,
    notes: tuple[str, bool] | None = None,
) -> HTMLResponse:
    locale = await SystemService(session).locale(
        actor.user_id, ",".join(request.headers.getlist("accept-language"))
    )
    return HTMLResponse(
        await ShoppingPaper(session).document(
            1,
            actor.user_id,
            locale,
            header=header,
            grouped=grouped,
            layout=layout,
            base_url=str(request.base_url).rstrip("/"),
            notes=notes,
            native_query=request.scope.get("query_string", b""),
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
    return await _native_shopping_paper(
        request, actor, session, header=header, grouped=grouped, layout=layout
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
    return await _native_shopping_paper(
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
    shopping = ShoppingService(session)
    return ShoppingListEditor.model_validate(await shopping.editor(list_id))


@router.get("/shopping-lists/items/editor")
async def shopping_item_editor(
    _actor: AuthenticatedActor, session: DbSession, item_id: int | None = None
) -> ShoppingItemEditor:
    shopping = ShoppingService(session)
    return ShoppingItemEditor.model_validate(await shopping.item_editor(item_id))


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
    locale = await SystemService(session).locale(
        actor.user_id, request.headers.get("accept-language", "")
    )
    return HTMLResponse(
        await ShoppingPaper(session).document(
            shopping_list_id,
            actor.user_id,
            locale,
            header=header,
            grouped=grouped,
            layout=layout,
            base_url=str(request.base_url).rstrip("/"),
        )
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
    locale = await SystemService(session).locale(
        actor.user_id, request.headers.get("accept-language", "")
    )
    return HTMLResponse(
        await ShoppingPaper(session).document(
            shopping_list_id,
            actor.user_id,
            locale,
            header=header,
            grouped=grouped,
            layout=layout,
            base_url=str(request.base_url).rstrip("/"),
            notes=(body.html, body.visible),
        )
    )


@router.get("/shopping-lists/{shopping_list_id}/notes/editor", response_class=HTMLResponse)
async def shopping_notes_editor(
    shopping_list_id: int,
    request: Request,
    actor: AuthenticatedActor,
    session: DbSession,
) -> HTMLResponse:
    shopping = await session.get(ShoppingList, shopping_list_id)
    if shopping is None:
        raise NotFoundError("Shopping list not found")
    locale = await SystemService(session).locale(
        actor.user_id, request.headers.get("accept-language", "")
    )
    document = await run_in_threadpool(notes_editor, shopping.description or "", locale)
    return HTMLResponse(document)


class ShoppingAddBody(BaseModel):
    product_id: int
    amount: Decimal = Field(default=Decimal("1"), gt=0)
    note: str | None = None
    shopping_list_id: int = 1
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
    actor: CurrentActor,
    session: DbSession,
) -> AddedShoppingItem:
    shopping = ShoppingService(session)
    actor.require("SHOPPINGLIST_ITEMS_ADD")
    return AddedShoppingItem.model_validate(
        await shopping.add_item(
            body.product_id,
            body.amount,
            shopping_list_id=body.shopping_list_id,
            note=body.note,
            qu_id=body.qu_id,
        )
    )


@router.post("/shopping-lists/{shopping_list_id}/items/{item_id}/purchase")
async def purchase_shopping_item(
    shopping_list_id: int,
    item_id: int,
    actor: AuthenticatedActor,
    session: DbSession,
) -> ShoppingPurchase:
    shopping = ShoppingService(session)
    actor.require("STOCK_PURCHASE")
    actor.require("SHOPPINGLIST_ITEMS_DELETE")
    return ShoppingPurchase.model_validate(
        await shopping.purchase_item(actor, shopping_list_id, item_id)
    )
