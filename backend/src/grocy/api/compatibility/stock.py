from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from grocy.api.auth import AuthenticatedActor, CurrentActor
from grocy.api.compatibility.stock_input import (
    EditInput,
    ShoppingInput,
    StockBody,
    barcode_input,
    product_input,
)
from grocy.api.locale import request_locale
from grocy.api.session import DbSession
from grocy.compatibility.lessql import query_parameters, query_rows
from grocy.compatibility.php import (
    PhpJSONResponse,
    argument_error,
    filter_bool,
    filter_int,
    int_argument,
    intval,
)
from grocy.core.actor import Actor
from grocy.core.errors import GrocyError
from grocy.core.php_values import empty, is_numeric
from grocy.db.native_schema import SCHEMA
from grocy.domains.printing.labels import product_label, stock_label
from grocy.domains.products.merge import merge_products
from grocy.domains.shopping.service import ShoppingService
from grocy.domains.stock import records
from grocy.domains.stock.barcode_lookup import external_barcode_lookup
from grocy.domains.stock.bookings import StockBookings
from grocy.domains.stock.entries import stock_entry_row
from grocy.domains.stock.reads import StockReads
from grocy.domains.stock.undo import undo_booking, undo_transaction

router = APIRouter(tags=["stock"])


@router.get("/api/stock")
async def stock_overview(_actor: CurrentActor, session: DbSession) -> list[dict[str, Any]]:
    return await StockReads(session).current_stock()


@router.get("/api/stock/volatile")
async def stock_volatile(
    request: Request,
    _actor: CurrentActor,
    session: DbSession,
) -> dict[str, Any]:
    value = query_parameters(request.scope["query_string"]).get("due_soon_days")
    days = intval(value) if not empty(value) and is_numeric(value) else 5
    return await StockReads(session).volatile(due_soon_days=days)


@router.get("/api/stock/entry/{entry_id}")
async def stock_get_entry(entry_id: str, _actor: CurrentActor, session: DbSession) -> Response:
    rows = await query_rows(
        session,
        "stock",
        {},
        where="id = ?",
        bindings=(entry_id,),
        columns=SCHEMA["tables"]["stock"],
    )
    return PhpJSONResponse(rows[0] if rows else None)


@router.put("/api/stock/entry/{entry_id}")
async def stock_edit_entry(
    request: Request, body: EditInput, actor: AuthenticatedActor, session: DbSession
) -> list[dict[str, Any]]:
    bookings = await _bookings(request, session, actor)
    result = await bookings.edit_entry(
        body.record_id,
        actor=actor,
        amount=body.amount,
        best_before_date=body.best_before_date,
        purchased_date=body.purchased_date,
        location_id=body.location_id,
        shopping_location_id=body.shopping_location_id,
        price=body.price,
        note=body.note,
        open=body.open,
    )
    await session.commit()
    return result


async def _bookings(request: Request, session: AsyncSession, actor: Actor) -> StockBookings:
    """Bookings with Grocy's statement-by-statement saves and the request's label locale."""
    return StockBookings(
        session,
        locale=await request_locale(request, session, actor.user_id),
        save_each_write=True,
    )


async def _label_details(stock: StockReads, product_id: int) -> dict[str, Any]:
    try:
        return await stock.product_details(product_id)
    except GrocyError as error:
        if error.details is not None:
            raise
        raise GrocyError(error.message, code=None) from error


@router.get("/api/stock/entry/{entry_id}/printlabel")
async def stock_entry_printlabel(
    entry_id: str, request: Request, actor: CurrentActor, session: DbSession
) -> Response:
    entry = await stock_entry_row(session, entry_id)
    if entry is None:
        raise argument_error(
            "Grocy\\Services\\StockService::GetProductDetails", 1, "productId", "int", None
        )
    details = await _label_details(StockReads(session), entry["product_id"])
    label = await stock_label(
        entry["product_id"],
        details,
        entry,
        entry["best_before_date"],
        await request_locale(request, session, actor.user_id),
    )
    return PhpJSONResponse(label)


@router.get("/api/stock/products/{product_id}")
async def stock_product(
    product_id: str, _actor: CurrentActor, session: DbSession
) -> dict[str, Any]:
    identity = int_argument(
        product_id, "Grocy\\Services\\StockService::GetProductDetails", "productId"
    )
    return await StockReads(session).product_details(identity)


@router.get("/api/stock/products/{product_id}/locations")
async def stock_product_locations(
    product_id: str, request: Request, _actor: CurrentActor, session: DbSession
) -> Response:
    return await _product_stock_rows(
        product_id, request, session, "stock_current_locations", "GetProductStockLocations"
    )


@router.get("/api/stock/products/{product_id}/entries")
async def stock_entries(
    product_id: str, request: Request, _actor: CurrentActor, session: DbSession
) -> Response:
    return await _product_stock_rows(
        product_id, request, session, "stock_next_use", "GetProductStockEntries"
    )


async def _product_stock_rows(
    product_id: str, request: Request, session: AsyncSession, table: str, method: str
) -> Response:
    identity = int_argument(product_id, "Grocy\\Services\\StockService::" + method, "productId")
    parameters = query_parameters(request.scope["query_string"])
    where = "product_id = ?"
    bindings = (identity,)
    if filter_bool(parameters.get("include_sub_products")):
        where = (
            "product_id = ? OR product_id IN "
            "(SELECT sub_product_id FROM products_resolved WHERE parent_product_id = ?)"
        )
        bindings = (identity, identity)
    if table == "stock_next_use":
        where = f"({where}) AND open IN (0, 1)"
    return PhpJSONResponse(
        await query_rows(session, table, parameters, where=where, bindings=bindings)
    )


@router.get("/api/stock/products/{product_id}/price-history")
async def stock_price_history(
    product_id: str, _actor: CurrentActor, session: DbSession
) -> list[dict]:
    identity = int_argument(
        product_id, "Grocy\\Services\\StockService::GetProductPriceHistory", "productId"
    )
    return await StockReads(session).price_history(identity)


async def _add(
    request: Request, body: StockBody, actor: Actor, session: AsyncSession
) -> list[dict[str, Any]]:
    bookings = await _bookings(request, session, actor)
    transaction_id = await bookings.purchase(
        actor,
        body.record_id,
        body.amount,
        best_before_date=body.best_before_date,
        purchased_date=body.purchased_date,
        price=Decimal(str(body.price)) if body.price is not None else None,
        location_id=body.location_id,
        shopping_location_id=body.shopping_location_id,
        note=body.note,
        transaction_type=body.transaction_type,
        exact_amount=body.exact_amount,
        stock_label_type=body.stock_label_type,
    )
    await session.commit()
    return await records.transaction(session, transaction_id)


@router.post("/api/stock/products/{product_id}/add")
async def stock_add(
    request: Request,
    body: Annotated[StockBody, product_input("add")],
    actor: AuthenticatedActor,
    session: DbSession,
) -> list[dict[str, Any]]:
    return await _add(request, body, actor, session)


async def _after_stock_reduction(session: AsyncSession, actor: Actor) -> None:
    # Grocy keeps the booking when the shopping list auto-add that follows it fails.
    await session.commit()
    await ShoppingService(session).auto_add_missing(actor.user_id)
    await session.commit()


async def _consume(
    request: Request, body: StockBody, actor: Actor, session: AsyncSession
) -> Response:
    bookings = await _bookings(request, session, actor)
    transaction_id = await bookings.consume(
        actor,
        body.record_id,
        body.amount,
        spoiled=body.spoiled,
        transaction_type=body.transaction_type,
        location_id=body.location_id,
        allow_subproduct_substitution=body.allow_subproduct_substitution,
        stock_entry_id=body.stock_entry_id,
        recipe_id=body.recipe_id,
        exact_amount=body.exact_amount,
    )
    await _after_stock_reduction(session, actor)
    return PhpJSONResponse(await records.transaction_rows(session, transaction_id))


@router.post("/api/stock/products/{product_id}/consume")
async def stock_consume(
    request: Request,
    body: Annotated[StockBody, product_input("consume")],
    actor: AuthenticatedActor,
    session: DbSession,
) -> Response:
    return await _consume(request, body, actor, session)


async def _open(
    request: Request, body: StockBody, actor: Actor, session: AsyncSession
) -> list[dict[str, Any]]:
    bookings = await _bookings(request, session, actor)
    transaction_id = await bookings.open(
        actor,
        body.record_id,
        body.amount,
        stock_entry_id=body.stock_entry_id,
        allow_subproduct_substitution=body.allow_subproduct_substitution,
    )
    await _after_stock_reduction(session, actor)
    return await records.transaction(session, transaction_id)


@router.post("/api/stock/products/{product_id}/open")
async def stock_open(
    request: Request,
    body: Annotated[StockBody, product_input("open")],
    actor: AuthenticatedActor,
    session: DbSession,
) -> list[dict[str, Any]]:
    return await _open(request, body, actor, session)


async def _transfer(
    request: Request, body: StockBody, actor: Actor, session: AsyncSession
) -> list[dict[str, Any]]:
    bookings = await _bookings(request, session, actor)
    transaction_id = await bookings.transfer(
        actor,
        body.record_id,
        body.amount,
        body.location_id_from,
        body.location_id_to,
        stock_entry_id=body.stock_entry_id,
    )
    await session.commit()
    return await records.transaction(session, transaction_id)


@router.post("/api/stock/products/{product_id}/transfer")
async def stock_transfer(
    request: Request,
    body: Annotated[StockBody, product_input("transfer")],
    actor: AuthenticatedActor,
    session: DbSession,
) -> list[dict[str, Any]]:
    return await _transfer(request, body, actor, session)


async def _inventory(
    request: Request, body: StockBody, actor: Actor, session: AsyncSession
) -> list[dict[str, Any]]:
    bookings = await _bookings(request, session, actor)
    transaction_id = await bookings.inventory(
        actor,
        body.record_id,
        body.new_amount,
        best_before_date=body.best_before_date,
        purchased_date=body.purchased_date,
        location_id=body.location_id,
        price=Decimal(str(body.price)) if body.price is not None else None,
        shopping_location_id=body.shopping_location_id,
        note=body.note,
        stock_label_type=body.stock_label_type,
    )
    transaction = await records.transaction_rows(session, transaction_id)
    if transaction[0]["amount"] < 0:
        await _after_stock_reduction(session, actor)
        return transaction
    await session.commit()
    return await records.transaction(session, transaction_id)


@router.post("/api/stock/products/{product_id}/inventory")
async def stock_inventory(
    request: Request,
    body: Annotated[StockBody, product_input("inventory")],
    actor: AuthenticatedActor,
    session: DbSession,
) -> list[dict[str, Any]]:
    return await _inventory(request, body, actor, session)


@router.get("/api/stock/products/{product_id}/printlabel")
async def stock_product_printlabel(
    product_id: str, _actor: CurrentActor, session: DbSession
) -> Response:
    product = int_argument(
        product_id, "Grocy\\Services\\StockService::GetProductDetails", "productId"
    )
    return PhpJSONResponse(await product_label(await _label_details(StockReads(session), product)))


@router.post(
    "/api/stock/products/{product_id_to_keep}/merge/{product_id_to_remove}", status_code=204
)
async def stock_merge_products(
    product_id_to_keep: str,
    product_id_to_remove: str,
    _actor: CurrentActor,
    session: DbSession,
) -> Response:
    keep, remove = filter_int(product_id_to_keep), filter_int(product_id_to_remove)
    if keep is None or remove is None:
        raise GrocyError(
            "Provided {productIdToKeep} or {productIdToRemove} is not a valid integer", code=None
        )
    if keep == remove:
        raise GrocyError("$productIdToKeep cannot equal $productIdToRemove", code=None)
    await merge_products(session, keep, remove)
    await session.commit()
    return Response(status_code=204)


@router.get("/api/stock/products/by-barcode/{barcode}")
async def stock_product_by_barcode(barcode: str, _actor: CurrentActor, session: DbSession) -> dict:
    stock = StockReads(session)
    identity = await stock.products.id_from_barcode(barcode)
    return await stock.product_details(identity)


@router.post("/api/stock/products/by-barcode/{barcode}/add")
async def stock_add_by_barcode(
    request: Request,
    body: Annotated[StockBody, barcode_input("add")],
    actor: AuthenticatedActor,
    session: DbSession,
) -> list[dict[str, Any]]:
    return await _add(request, body, actor, session)


@router.post("/api/stock/products/by-barcode/{barcode}/consume")
async def stock_consume_by_barcode(
    request: Request,
    body: Annotated[StockBody, barcode_input("consume")],
    actor: AuthenticatedActor,
    session: DbSession,
) -> Response:
    return await _consume(request, body, actor, session)


@router.post("/api/stock/products/by-barcode/{barcode}/open")
async def stock_open_by_barcode(
    request: Request,
    body: Annotated[StockBody, barcode_input("open")],
    actor: AuthenticatedActor,
    session: DbSession,
) -> list[dict[str, Any]]:
    return await _open(request, body, actor, session)


@router.post("/api/stock/products/by-barcode/{barcode}/transfer")
async def stock_transfer_by_barcode(
    request: Request,
    body: Annotated[StockBody, barcode_input("transfer")],
    actor: AuthenticatedActor,
    session: DbSession,
) -> list[dict[str, Any]]:
    return await _transfer(request, body, actor, session)


@router.post("/api/stock/products/by-barcode/{barcode}/inventory")
async def stock_inventory_by_barcode(
    request: Request,
    body: Annotated[StockBody, barcode_input("inventory")],
    actor: AuthenticatedActor,
    session: DbSession,
) -> list[dict[str, Any]]:
    return await _inventory(request, body, actor, session)


@router.get("/api/stock/locations/{location_id}/entries")
async def stock_location_entries(
    location_id: str, request: Request, _actor: CurrentActor, session: DbSession
) -> Response:
    exists = await session.scalar(
        text("SELECT 1 FROM locations WHERE id=:location AND active=1"), {"location": location_id}
    )
    if not exists:
        raise GrocyError("Location does not exist", status_code=500, code=None)
    return PhpJSONResponse(
        await query_rows(
            session,
            "stock",
            query_parameters(request.scope["query_string"]),
            where="location_id = ?",
            bindings=(location_id,),
            columns=SCHEMA["tables"]["stock"],
        )
    )


@router.post("/api/stock/shoppinglist/add-missing-products", status_code=204)
async def stock_shopping_add_missing(body: ShoppingInput, session: DbSession) -> Response:
    await ShoppingService(session).add_missing_products(shopping_list_id=body.list_id)
    await session.commit()
    return Response(status_code=204)


@router.post("/api/stock/shoppinglist/add-overdue-products", status_code=204)
async def stock_shopping_add_overdue(body: ShoppingInput, session: DbSession) -> Response:
    await ShoppingService(session).add_overdue_products(shopping_list_id=body.list_id)
    await session.commit()
    return Response(status_code=204)


@router.post("/api/stock/shoppinglist/add-expired-products", status_code=204)
async def stock_shopping_add_expired(body: ShoppingInput, session: DbSession) -> Response:
    await ShoppingService(session).add_expired_products(shopping_list_id=body.list_id)
    await session.commit()
    return Response(status_code=204)


@router.post("/api/stock/shoppinglist/clear", status_code=204)
async def stock_shopping_clear(body: ShoppingInput, session: DbSession) -> Response:
    await ShoppingService(session).clear_list(
        shopping_list_id=body.list_id, done_only=body.done_only
    )
    await session.commit()
    return Response(status_code=204)


@router.post("/api/stock/shoppinglist/add-product", status_code=204)
async def stock_shopping_add_product(body: ShoppingInput, session: DbSession) -> Response:
    await ShoppingService(session).add_product(
        body.product_id,
        body.product_amount,
        shopping_list_id=body.list_id,
        note=body.note,
        qu_id=body.qu_id,
    )
    await session.commit()
    return Response(status_code=204)


@router.post("/api/stock/shoppinglist/remove-product", status_code=204)
async def stock_shopping_remove_product(
    body: ShoppingInput, actor: CurrentActor, session: DbSession
) -> Response:
    await ShoppingService(session).remove_product(
        actor.user_id, body.product_id, body.product_amount, shopping_list_id=body.list_id
    )
    await session.commit()
    return Response(status_code=204)


@router.get("/api/stock/bookings/{booking_id}")
async def stock_get_booking(booking_id: str, _actor: CurrentActor, session: DbSession) -> Response:
    identity = int_argument(
        booking_id, "Grocy\\Services\\StockService::GetStockBooking", "bookingId"
    )
    rows = await query_rows(
        session,
        "stock_log",
        {},
        where="id = ?",
        bindings=(identity,),
        columns=SCHEMA["tables"]["stock_log"],
    )
    if not rows:
        raise GrocyError("Stock booking does not exist", code=None)
    return PhpJSONResponse(rows[0])


@router.post("/api/stock/bookings/{booking_id}/undo", status_code=204)
async def stock_undo(booking_id: str, _actor: CurrentActor, session: DbSession) -> Response:
    identity = int_argument(booking_id, "Grocy\\Services\\StockService::UndoBooking", "bookingId")
    await undo_booking(session, identity)
    await session.commit()
    return Response(status_code=204)


@router.get("/api/stock/transactions/{transaction_id}")
async def stock_get_transaction(
    transaction_id: str, _actor: CurrentActor, session: DbSession
) -> Response:
    return PhpJSONResponse(await records.transaction_rows(session, transaction_id))


@router.post("/api/stock/transactions/{transaction_id}/undo", status_code=204)
async def stock_undo_transaction(
    transaction_id: str, _actor: CurrentActor, session: DbSession
) -> Response:
    await undo_transaction(session, transaction_id)
    await session.commit()
    return Response(status_code=204)


@router.get("/api/stock/barcodes/external-lookup/{barcode}")
async def stock_external_barcode_lookup(
    barcode: str,
    actor: CurrentActor,
    session: DbSession,
    add: Annotated[str | None, Query()] = None,
) -> dict[str, Any] | None:
    return await external_barcode_lookup(session, actor, barcode, add=add == "true")
