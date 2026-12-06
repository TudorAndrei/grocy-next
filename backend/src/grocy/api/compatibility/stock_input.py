"""Parse stock inputs after the legacy permission and text filter checks."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import Depends, Request

from grocy.api.auth import AuthenticatedActor, CurrentActor
from grocy.api.session import DbSession
from grocy.compatibility.input import json_body
from grocy.compatibility.php import (
    argument_error,
    body_array,
    filter_bool,
    int_argument,
    intval,
    is_iso_date,
    php_string,
    request_body,
    require_permission,
)
from grocy.core.errors import GrocyError
from grocy.core.php_values import empty, is_numeric, truthy
from grocy.db.dates import parse_date
from grocy.domains.products.barcodes import parse_product_code
from grocy.domains.products.service import ProductsService
from grocy.domains.shopping.service import DEFAULT_SHOPPING_LIST_ID
from grocy.domains.stock.types import TransactionType


@dataclass
class StockBody:
    amount: Decimal
    new_amount: Decimal
    record_id: int = 0
    best_before_date: date | None = None
    purchased_date: date | None = None
    price: Decimal | None = None
    location_id: int | None = None
    shopping_location_id: int | None = None
    note: Any = None
    stock_label_type: int = 0
    transaction_type: str = TransactionType.PURCHASE
    exact_amount: bool = False
    spoiled: bool = False
    allow_subproduct_substitution: bool = False
    stock_entry_id: str | None = None
    recipe_id: int | None = None
    location_id_from: int = 0
    location_id_to: int = 0
    open: Any = None


def _decimal(value: Any, function: str, name: str, position: int = 2) -> Decimal:
    if isinstance(value, bool):
        return Decimal(int(value))
    if not is_numeric(value):
        raise argument_error(function, position, name, "float", value)
    return Decimal(str(float(value)))


def _number(values: dict[str, Any], name: str) -> int | None:
    value = values.get(name)
    return intval(value) if is_numeric(value) else None


def _date(values: dict[str, Any], name: str) -> date | None:
    value = values.get(name)
    return parse_date(php_string(value)) if name in values and is_iso_date(value) else None


StockAction = Literal["add", "consume", "open", "transfer", "inventory", "edit"]

_PERMISSIONS: dict[StockAction, str] = {
    "add": "PURCHASE",
    "consume": "CONSUME",
    "open": "OPEN",
    "transfer": "TRANSFER",
    "inventory": "INVENTORY",
    "edit": "EDIT",
}
_METHODS: dict[StockAction, str] = {
    "add": "AddProduct",
    "consume": "ConsumeProduct",
    "open": "OpenProduct",
    "transfer": "TransferProduct",
    "inventory": "InventoryProduct",
    "edit": "EditStockEntry",
}


async def stock_body(
    action: StockAction,
    request: Request,
    actor: AuthenticatedActor,
    session: DbSession,
    *,
    identity: Any = None,
    barcode: str | None = None,
) -> StockBody:
    """The body of a stock action on a product id, a barcode, or a stock entry id.

    Grocy resolves a barcode before it checks the action's permission.
    """
    if barcode is not None:
        identity = await ProductsService(session).id_from_barcode(barcode)
    require_permission(actor, "STOCK_" + _PERMISSIONS[action], caught=barcode is not None)
    try:
        values = await json_body(request)
    except GrocyError as error:
        if barcode is not None and error.status_code == 400:
            raise GrocyError(error.message, code=None) from error
        raise
    function = "Grocy\\Services\\StockService::" + _METHODS[action]
    name = "new_amount" if action == "inventory" else "amount"
    if name not in values:
        message = "An new amount is required" if action == "inventory" else "An amount is required"
        raise GrocyError(message, code=None)
    if action == "transfer":
        for key, direction in (("location_id_from", "from"), ("location_id_to", "to")):
            if key not in values:
                raise GrocyError(f"A transfer {direction} location is required", code=None)
    record_id = int_argument(
        str(identity), function, "stockRowId" if action == "edit" else "productId"
    )
    amount = _decimal(values[name], function, "newAmount" if action == "inventory" else "amount")
    body = StockBody(amount=amount, new_amount=amount, record_id=record_id)
    if action in {"add", "consume", "transfer"} and amount <= 0:
        raise GrocyError("Amount can't be <= 0", code=None)
    if action in {"add", "inventory", "edit"}:
        body.best_before_date = _date(values, "best_before_date")
        body.purchased_date = _date(values, "purchased_date")
        body.price = Decimal(values["price"]) if is_numeric(values.get("price")) else None
        body.location_id = _number(values, "location_id")
        body.shopping_location_id = _number(values, "shopping_location_id")
        body.stock_label_type = _number(values, "stock_label_type") or 0
        body.note = values.get("note") or None
    if action == "add":
        body.transaction_type = values.get("transaction_type") or TransactionType.PURCHASE
    if action == "consume":
        spoiled = values.get("spoiled", False)
        if isinstance(spoiled, (dict, list)):
            raise argument_error(function, 3, "spoiled", "bool", spoiled)
        body.spoiled = truthy(spoiled)
        body.recipe_id = _number(values, "recipe_id")
        body.location_id = (
            _number(values, "location_id") if not empty(values.get("location_id")) else None
        )
        body.exact_amount = truthy(values.get("exact_amount"))
        # Grocy's controller checks for "transaction_type" but reads "transactiontype".
        body.transaction_type = (
            values["transactiontype"]
            if "transaction_type" in values and not empty(values.get("transactiontype"))
            else TransactionType.CONSUME
        )
    if action in {"consume", "open", "transfer"}:
        code = parse_product_code(barcode) if barcode is not None else None
        if code and code[1]:
            values["stock_entry_id"] = code[1]
        value = values.get("stock_entry_id")
        body.stock_entry_id = php_string(value) if not empty(value) else None
        body.allow_subproduct_substitution = truthy(values.get("allow_subproduct_substitution"))
    if action == "transfer":
        for key, position, parameter in (
            ("location_id_from", 3, "locationIdFrom"),
            ("location_id_to", 4, "locationIdTo"),
        ):
            value = _decimal(values[key], function, parameter, position)
            setattr(body, key, int(value))
    if action == "edit":
        body.open = values.get("open")
    return body


def product_input(action: StockAction) -> Any:
    async def parse(
        product_id: str, request: Request, actor: AuthenticatedActor, session: DbSession
    ) -> StockBody:
        return await stock_body(action, request, actor, session, identity=product_id)

    return Depends(parse)


def barcode_input(action: StockAction) -> Any:
    async def parse(
        barcode: str, request: Request, actor: AuthenticatedActor, session: DbSession
    ) -> StockBody:
        return await stock_body(action, request, actor, session, barcode=barcode)

    return Depends(parse)


async def _entry_body(
    entry_id: str, request: Request, actor: AuthenticatedActor, session: DbSession
) -> StockBody:
    return await stock_body("edit", request, actor, session, identity=entry_id)


EditInput = Annotated[StockBody, Depends(_entry_body)]


@dataclass
class ShoppingBody:
    list_id: int = DEFAULT_SHOPPING_LIST_ID
    done_only: bool = False
    product_id: int = 0
    product_amount: Decimal = Decimal("1")
    note: Any = None
    # Grocy's -1 means the product's purchase unit.
    qu_id: Any = -1


async def shopping_body(request: Request, _actor: CurrentActor) -> ShoppingBody:
    values = body_array(await request_body(request, caught=True))
    body = ShoppingBody()
    for name in ("list_id", "product_id", "product_amount"):
        value = values.get(name)
        if not empty(value) and is_numeric(value):
            parsed = intval(value)
            setattr(body, name, Decimal(parsed) if name == "product_amount" else parsed)
    body.done_only = filter_bool(values.get("done_only"))
    body.note = values.get("note") if not empty(values.get("note")) else None
    body.qu_id = values.get("qu_id") if not empty(values.get("qu_id")) else -1
    if request.url.path.endswith(("/add-product", "/remove-product")) and body.product_id == 0:
        raise GrocyError("No product id was supplied", code=None)
    return body


ShoppingInput = Annotated[ShoppingBody, Depends(shopping_body)]
