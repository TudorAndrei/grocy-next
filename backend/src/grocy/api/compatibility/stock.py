from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from grocy.api.auth import AuthenticatedActor, CurrentActor
from grocy.api.compatibility.stock_input import ShoppingInput, StockInput
from grocy.compatibility.lessql import query_parameters, query_rows
from grocy.compatibility.php import (
    PhpJSONResponse,
    argument_error,
    filter_bool,
    filter_int,
    int_argument,
    intval,
)
from grocy.core.auth import DbSession
from grocy.core.errors import GrocyError
from grocy.core.php_values import empty, is_numeric
from grocy.db.compatibility_views import configure_compatibility_queries
from grocy.db.native_schema import SCHEMA
from grocy.domains.printing import product_label, stock_entry, stock_label
from grocy.domains.shopping.service import ShoppingService
from grocy.domains.stock.legacy_consume import LegacyStockConsumption
from grocy.domains.stock.service import StockService

router = APIRouter(tags=["stock"])


@router.get("/api/stock")
async def stock_overview(_actor: CurrentActor, session: DbSession) -> list[dict[str, Any]]:
    stock = StockService(session)
    return await stock.current_stock()


@router.get("/api/stock/volatile")
async def stock_volatile(
    request: Request,
    _actor: CurrentActor,
    session: DbSession,
) -> dict[str, Any]:
    stock = StockService(session)
    value = query_parameters(request.scope["query_string"]).get("due_soon_days")
    days = intval(value) if not empty(value) and is_numeric(value) else 5
    return await stock.volatile(due_soon_days=days)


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
    entry_id: str,
    body: StockInput,
    actor: AuthenticatedActor,
    session: DbSession,
) -> list[dict[str, Any]]:
    stock = StockService(session)
    fields: dict[str, Any] = {
        "amount": body.amount,
        "best_before_date": body.best_before_date,
        "purchased_date": body.purchased_date,
        "location_id": body.location_id,
        "shopping_location_id": body.shopping_location_id,
        "price": body.price,
        "note": body.note,
        "open": body.open,
    }
    return await stock.edit_entry(body.record_id, actor=actor, **fields)


async def _label_details(stock: StockService, product_id: int) -> dict[str, Any]:
    try:
        return await stock.product_details(product_id)
    except GrocyError as error:
        if error.details is not None:
            raise
        raise GrocyError(error.message, code=None) from error


@router.get("/api/stock/entry/{entry_id}/printlabel")
async def stock_entry_printlabel(
    entry_id: str, _actor: CurrentActor, session: DbSession
) -> Response:
    stock = StockService(session)
    entry = await stock_entry(session, entry_id)
    if entry is None:
        raise argument_error(
            "Grocy\\Services\\StockService::GetProductDetails", 1, "productId", "int", None
        )
    details = await _label_details(stock, entry["product_id"])
    label = await stock_label(entry["product_id"], details, entry, entry["best_before_date"])
    return PhpJSONResponse(label)


@router.get("/api/stock/products/{product_id}")
async def stock_product(
    product_id: str, _actor: CurrentActor, session: DbSession
) -> dict[str, Any]:
    stock = StockService(session)
    identity = int_argument(
        product_id, "Grocy\\Services\\StockService::GetProductDetails", "productId"
    )
    return await stock.product_details(identity)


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
    await configure_compatibility_queries(session)
    return PhpJSONResponse(
        await query_rows(session, table, parameters, where=where, bindings=bindings)
    )


@router.get("/api/stock/products/{product_id}/price-history")
async def stock_price_history(
    product_id: str, _actor: CurrentActor, session: DbSession
) -> list[dict]:
    stock = StockService(session)
    identity = int_argument(
        product_id, "Grocy\\Services\\StockService::GetProductPriceHistory", "productId"
    )
    return await stock.price_history(identity)


@router.post("/api/stock/products/{product_id}/add")
async def stock_add(
    product_id: str, body: StockInput, actor: AuthenticatedActor, session: DbSession
) -> list[dict[str, Any]]:
    stock = StockService(session)
    return await stock.purchase(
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


@router.post("/api/stock/products/{product_id}/consume")
async def stock_consume(
    product_id: str, body: StockInput, actor: AuthenticatedActor, session: DbSession
) -> Response:
    stock = StockService(session)
    legacy = LegacyStockConsumption(stock.session)
    transaction = await legacy.consume(
        actor,
        body.record_id,
        float(body.amount),
        spoiled=body.spoiled,
        transaction_type=body.transaction_type,
        location_id=body.location_id,
        allow_subproduct_substitution=body.allow_subproduct_substitution,
        stock_entry_id=body.stock_entry_id,
        recipe_id=body.recipe_id,
        exact_amount=body.exact_amount,
    )
    return PhpJSONResponse(await legacy.bookings(transaction))


@router.post("/api/stock/products/{product_id}/open")
async def stock_open(
    product_id: str, body: StockInput, actor: AuthenticatedActor, session: DbSession
) -> list[dict[str, Any]]:
    stock = StockService(session)
    return await stock.open(
        actor,
        body.record_id,
        body.amount,
        stock_entry_id=body.stock_entry_id,
        allow_subproduct_substitution=body.allow_subproduct_substitution,
    )


@router.post("/api/stock/products/{product_id}/transfer")
async def stock_transfer(
    product_id: str, body: StockInput, actor: AuthenticatedActor, session: DbSession
) -> list[dict[str, Any]]:
    stock = StockService(session)
    return await stock.transfer(
        actor,
        body.record_id,
        body.amount,
        body.location_id_from,
        body.location_id_to,
        stock_entry_id=body.stock_entry_id,
    )


@router.post("/api/stock/products/{product_id}/inventory")
async def stock_inventory(
    product_id: str, body: StockInput, actor: AuthenticatedActor, session: DbSession
) -> list[dict[str, Any]]:
    stock = StockService(session)
    details = await stock.product_details(body.record_id)
    product = details["product"]
    tare = product["enable_tare_weight_handling"] == 1
    container = float(product["tare_weight"]) if tare else 0.0
    current = float(details["stock_amount"])
    counted = float(body.new_amount)
    if counted < current + container:
        legacy = LegacyStockConsumption(stock.session)
        transaction = await legacy.consume(
            actor,
            body.record_id,
            counted if tare else current - counted,
            transaction_type="inventory-correction",
        )
        return await legacy.bookings(transaction)
    return await stock.inventory(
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


@router.get("/api/stock/products/{product_id}/printlabel")
async def stock_product_printlabel(
    product_id: str, _actor: CurrentActor, session: DbSession
) -> Response:
    stock = StockService(session)
    product = int_argument(
        product_id, "Grocy\\Services\\StockService::GetProductDetails", "productId"
    )
    return PhpJSONResponse(await product_label(await _label_details(stock, product)))


@router.post(
    "/api/stock/products/{product_id_to_keep}/merge/{product_id_to_remove}", status_code=204
)
async def stock_merge_products(
    product_id_to_keep: str,
    product_id_to_remove: str,
    _actor: CurrentActor,
    session: DbSession,
) -> Response:
    stock = StockService(session)
    keep, remove = filter_int(product_id_to_keep), filter_int(product_id_to_remove)
    if keep is None or remove is None:
        raise GrocyError(
            "Provided {productIdToKeep} or {productIdToRemove} is not a valid integer", code=None
        )
    if keep == remove:
        raise GrocyError("$productIdToKeep cannot equal $productIdToRemove", code=None)
    await stock.merge_products(keep, remove)
    return Response(status_code=204)


@router.get("/api/stock/products/by-barcode/{barcode}")
async def stock_product_by_barcode(barcode: str, _actor: CurrentActor, session: DbSession) -> dict:
    stock = StockService(session)
    identity = await stock.products.id_from_barcode(barcode)
    return await stock.product_details(identity)


@router.post("/api/stock/products/by-barcode/{barcode}/add")
async def stock_add_by_barcode(
    barcode: str, body: StockInput, actor: AuthenticatedActor, session: DbSession
) -> list[dict[str, Any]]:
    return await stock_add(str(body.record_id), body, actor, session)


@router.post("/api/stock/products/by-barcode/{barcode}/consume")
async def stock_consume_by_barcode(
    barcode: str, body: StockInput, actor: AuthenticatedActor, session: DbSession
) -> Response:
    return await stock_consume(str(body.record_id), body, actor, session)


@router.post("/api/stock/products/by-barcode/{barcode}/open")
async def stock_open_by_barcode(
    barcode: str, body: StockInput, actor: AuthenticatedActor, session: DbSession
) -> list[dict[str, Any]]:
    return await stock_open(str(body.record_id), body, actor, session)


@router.post("/api/stock/products/by-barcode/{barcode}/transfer")
async def stock_transfer_by_barcode(
    barcode: str, body: StockInput, actor: AuthenticatedActor, session: DbSession
) -> list[dict[str, Any]]:
    return await stock_transfer(str(body.record_id), body, actor, session)


@router.post("/api/stock/products/by-barcode/{barcode}/inventory")
async def stock_inventory_by_barcode(
    barcode: str, body: StockInput, actor: AuthenticatedActor, session: DbSession
) -> list[dict[str, Any]]:
    return await stock_inventory(str(body.record_id), body, actor, session)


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
    shopping = ShoppingService(session)
    await shopping.add_missing_products(shopping_list_id=body.list_id)
    return Response(status_code=204)


@router.post("/api/stock/shoppinglist/add-overdue-products", status_code=204)
async def stock_shopping_add_overdue(body: ShoppingInput, session: DbSession) -> Response:
    shopping = ShoppingService(session)
    await shopping.add_overdue_products(shopping_list_id=body.list_id)
    return Response(status_code=204)


@router.post("/api/stock/shoppinglist/add-expired-products", status_code=204)
async def stock_shopping_add_expired(body: ShoppingInput, session: DbSession) -> Response:
    shopping = ShoppingService(session)
    await shopping.add_expired_products(shopping_list_id=body.list_id)
    return Response(status_code=204)


@router.post("/api/stock/shoppinglist/clear", status_code=204)
async def stock_shopping_clear(body: ShoppingInput, session: DbSession) -> Response:
    shopping = ShoppingService(session)
    await shopping.clear_list(shopping_list_id=body.list_id, done_only=body.done_only)
    return Response(status_code=204)


@router.post("/api/stock/shoppinglist/add-product", status_code=204)
async def stock_shopping_add_product(body: ShoppingInput, session: DbSession) -> Response:
    shopping = ShoppingService(session)
    await shopping.add_product(
        body.product_id,
        body.product_amount,
        shopping_list_id=body.list_id,
        note=body.note,
        qu_id=body.qu_id,
    )
    return Response(status_code=204)


@router.post("/api/stock/shoppinglist/remove-product", status_code=204)
async def stock_shopping_remove_product(body: ShoppingInput, session: DbSession) -> Response:
    shopping = ShoppingService(session)
    await shopping.remove_product(
        body.product_id, body.product_amount, shopping_list_id=body.list_id
    )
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
    stock = StockService(session)
    identity = int_argument(booking_id, "Grocy\\Services\\StockService::UndoBooking", "bookingId")
    await stock.undo_booking(identity)
    return Response(status_code=204)


@router.get("/api/stock/transactions/{transaction_id}")
async def stock_get_transaction(
    transaction_id: str, _actor: CurrentActor, session: DbSession
) -> Response:
    return PhpJSONResponse(await LegacyStockConsumption(session).bookings(transaction_id))


@router.post("/api/stock/transactions/{transaction_id}/undo", status_code=204)
async def stock_undo_transaction(
    transaction_id: str, _actor: CurrentActor, session: DbSession
) -> Response:
    stock = StockService(session)
    await stock.undo_transaction(transaction_id)
    return Response(status_code=204)


@router.get("/api/stock/barcodes/external-lookup/{barcode}")
async def stock_external_barcode_lookup(
    barcode: str,
    actor: CurrentActor,
    session: DbSession,
    add: Annotated[str | None, Query()] = None,
) -> dict[str, Any] | None:
    stock = StockService(session)
    return await stock.external_barcode_lookup(actor, barcode, add=add == "true")
