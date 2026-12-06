from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from types import FunctionType
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from grocy.core.actor import Actor
from grocy.core.time import server_timestamp
from grocy.db.models.mealplan import MealPlanEntry
from grocy.domains.catalog.objects import GenericObjectsService
from grocy.domains.household.service import HouseholdService
from grocy.domains.nutrition.evidence import EvidenceService
from grocy.domains.nutrition.schemas import (
    NutritionProposeRequest,
    NutritionUpsertRequest,
    ProposalStatus,
)
from grocy.domains.nutrition.service import NutritionService
from grocy.domains.nutrition.totals import NutritionTotalsService
from grocy.domains.products.service import ProductsService
from grocy.domains.recipes.service import RecipesService
from grocy.domains.shopping.service import DEFAULT_SHOPPING_LIST_ID, ShoppingService
from grocy.domains.stock import records
from grocy.domains.stock.bookings import StockBookings
from grocy.domains.stock.reads import StockReads
from grocy.domains.stock.undo import undo_booking, undo_transaction


@dataclass(frozen=True, slots=True)
class Tool:
    function: Callable[..., Awaitable[Any]]
    permission: str
    write: bool


# Tools in catalog order. The decorator keeps each tool's metadata next to it.
TOOLS: dict[str, Tool] = {}


def tool[F: FunctionType](permission: str, *, write: bool = False) -> Callable[[F], F]:
    """Register an MCP tool with the permission it needs and whether it writes."""

    def register(function: F) -> F:
        TOOLS[function.__name__] = Tool(function, permission, write)
        return function

    return register


def _decimal(value: float | None) -> Decimal | None:
    return None if value is None else Decimal(str(value))


@tool("STOCK")
async def products_search(
    session: AsyncSession,
    query: str,
    limit: int = 25,
) -> list[dict[str, Any]]:
    service = ProductsService(session)
    rows = await service.search(query, limit=limit)
    result: list[dict[str, Any]] = []
    for row in rows:
        amount = await service.stock_amount(row.id)
        result.append(service.serialize(row, stock_amount=amount))
    return result


@tool("STOCK")
async def products_get(session: AsyncSession, product_id: int) -> dict[str, Any]:
    service = ProductsService(session)
    product = await service.get(product_id)
    amount = await service.stock_amount(product_id)
    return service.serialize(product, stock_amount=amount)


@tool("STOCK")
async def inventory_list(
    session: AsyncSession,
    product_id: int | None = None,
    location_id: int | None = None,
) -> list[dict[str, Any]]:
    return await StockReads(session).list_inventory(
        product_id=product_id,
        location_id=location_id,
    )


@tool("STOCK_PURCHASE", write=True)
async def inventory_purchase(
    session: AsyncSession,
    actor: Actor,
    product_id: int,
    amount: float,
    best_before_date: str | None = None,
    price: float | None = None,
    location_id: int | None = None,
) -> list[dict[str, Any]]:
    """Purchase an amount of a product. Returns the transaction's bookings."""
    bbd = date.fromisoformat(best_before_date) if best_before_date else None
    transaction_id = await StockBookings(session).purchase(
        actor,
        product_id,
        Decimal(str(amount)),
        best_before_date=bbd,
        price=_decimal(price),
        location_id=location_id,
    )
    return await records.transaction(session, transaction_id)


@tool("STOCK_CONSUME", write=True)
async def inventory_consume(
    session: AsyncSession,
    actor: Actor,
    product_id: int,
    amount: float,
    spoiled: bool = False,
    location_id: int | None = None,
) -> list[dict[str, Any]]:
    """Consume an amount of a product. Returns the transaction's bookings."""
    transaction_id = await StockBookings(session).consume(
        actor,
        product_id,
        Decimal(str(amount)),
        spoiled=spoiled,
        location_id=location_id,
        exact_amount=True,
        require_selected_stock=True,
    )
    await ShoppingService(session).auto_add_missing(actor.user_id)
    return await records.transaction(session, transaction_id)


@tool("STOCK_TRANSFER", write=True)
async def inventory_transfer(
    session: AsyncSession,
    actor: Actor,
    product_id: int,
    amount: float,
    location_id_from: int,
    location_id_to: int,
    stock_entry_id: str | None = None,
) -> list[dict[str, Any]]:
    """Move stock of a product between two locations. Returns the transaction's bookings."""
    transaction_id = await StockBookings(session).transfer(
        actor,
        product_id,
        Decimal(str(amount)),
        location_id_from,
        location_id_to,
        stock_entry_id=stock_entry_id,
    )
    return await records.transaction(session, transaction_id)


@tool("STOCK_OPEN", write=True)
async def inventory_open(
    session: AsyncSession,
    actor: Actor,
    product_id: int,
    amount: float = 1,
    stock_entry_id: str | None = None,
) -> list[dict[str, Any]]:
    """Mark an amount of a product as opened. Returns the transaction's bookings."""
    transaction_id = await StockBookings(session).open(
        actor,
        product_id,
        Decimal(str(amount)),
        stock_entry_id=stock_entry_id,
    )
    await ShoppingService(session).auto_add_missing(actor.user_id)
    return await records.transaction(session, transaction_id)


@tool("STOCK_INVENTORY", write=True)
async def inventory_set_amount(
    session: AsyncSession,
    actor: Actor,
    product_id: int,
    new_amount: float,
    best_before_date: str | None = None,
    location_id: int | None = None,
    price: float | None = None,
    note: str | None = None,
) -> list[dict[str, Any]]:
    """Set the counted stock amount of a product (an inventory correction)."""
    transaction_id = await StockBookings(session).inventory(
        actor,
        product_id,
        Decimal(str(new_amount)),
        best_before_date=date.fromisoformat(best_before_date) if best_before_date else None,
        location_id=location_id,
        price=_decimal(price),
        note=note,
    )
    bookings = await records.transaction(session, transaction_id)
    if bookings[0]["amount"] < 0:
        await ShoppingService(session).auto_add_missing(actor.user_id)
    return bookings


@tool("STOCK_EDIT", write=True)
async def stock_undo(
    session: AsyncSession,
    actor: Actor,
    booking_id: int | None = None,
    transaction_id: str | None = None,
) -> dict[str, Any]:
    """Undo one stock booking or a whole transaction. Give exactly one of the two ids."""
    if (booking_id is None) == (transaction_id is None):
        raise ValueError("Give exactly one of booking_id or transaction_id")
    if booking_id is not None:
        return await undo_booking(session, booking_id)
    assert transaction_id is not None
    return await undo_transaction(session, transaction_id)


@tool("CHORES")
async def chores_list(session: AsyncSession) -> list[dict[str, Any]]:
    """List chores with their next estimated execution time and assignee."""
    return await HouseholdService(session).current_chores({})


@tool("CHORE_TRACK_EXECUTION", write=True)
async def chore_execute(
    session: AsyncSession,
    actor: Actor,
    chore_id: int,
    tracked_time: str | None = None,
    done_by: int | None = None,
    skipped: bool = False,
) -> dict[str, Any] | None:
    """Track an execution of a chore. Defaults: now, done by the calling user."""
    household = HouseholdService(session)
    execution = await household.track_chore(
        actor,
        chore_id,
        tracked_time or server_timestamp(),
        done_by if done_by is not None else actor.user_id,
        skipped,
    )
    return await household.chore_execution(execution)


@tool("TASKS")
async def tasks_list(session: AsyncSession) -> list[dict[str, Any]]:
    """List tasks with their due date, category, and assignee."""
    return await HouseholdService(session).current_tasks({})


@tool("TASKS_MARK_COMPLETED", write=True)
async def task_complete(
    session: AsyncSession,
    task_id: int,
    done_time: str | None = None,
) -> dict[str, Any]:
    """Mark a task as completed. The default completion time is now."""
    when = done_time or server_timestamp()
    await HouseholdService(session).mark_task_completed(str(task_id), when)
    return {"task_id": task_id, "done": True, "done_time": when}


@tool("BATTERIES")
async def batteries_list(session: AsyncSession) -> list[dict[str, Any]]:
    """List batteries with their last charge and next estimated charge time."""
    return await HouseholdService(session).current_batteries({})


@tool("BATTERIES_TRACK_CHARGE_CYCLE", write=True)
async def battery_charge(
    session: AsyncSession,
    battery_id: int,
    tracked_time: str | None = None,
) -> dict[str, Any] | None:
    """Track a charge cycle of a battery. The default time is now."""
    household = HouseholdService(session)
    cycle = await household.track_charge_cycle(battery_id, tracked_time or server_timestamp())
    return await household.charge_cycle(cycle)


def _meal_entry(entry: MealPlanEntry) -> dict[str, Any]:
    return {
        "id": entry.id,
        "day": entry.day.isoformat(),
        "type": entry.type,
        "recipe_id": entry.recipe_id,
        "recipe_servings": None if entry.recipe_servings is None else float(entry.recipe_servings),
        "product_id": entry.product_id,
        "product_amount": None if entry.product_amount is None else float(entry.product_amount),
        "product_qu_id": entry.product_qu_id,
        "note": entry.note,
        "section_id": entry.section_id,
        "done": bool(entry.done),
    }


@tool("RECIPES_MEALPLAN")
async def meal_plan_get(session: AsyncSession, start: str, end: str) -> list[dict[str, Any]]:
    """List meal plan entries from start to end (both ISO dates, inclusive)."""
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if last < first:
        raise ValueError("end must not be before start")
    stmt = (
        select(MealPlanEntry)
        .where(MealPlanEntry.day >= first, MealPlanEntry.day <= last)
        .order_by(MealPlanEntry.day, MealPlanEntry.id)
    )
    return [_meal_entry(entry) for entry in (await session.execute(stmt)).scalars()]


@tool("RECIPES_MEALPLAN", write=True)
async def meal_plan_add(
    session: AsyncSession,
    day: str,
    type: str = "recipe",
    recipe_id: int | None = None,
    recipe_servings: float | None = None,
    product_id: int | None = None,
    product_amount: float | None = None,
    product_qu_id: int | None = None,
    note: str | None = None,
    section_id: int | None = None,
) -> dict[str, Any]:
    """Add a meal plan entry on an ISO date. Type is recipe, product, or note."""
    payload: dict[str, Any] = {"day": date.fromisoformat(day).isoformat(), "type": type}
    optional = {
        "recipe_id": recipe_id,
        "recipe_servings": recipe_servings,
        "product_id": product_id,
        "product_amount": product_amount,
        "product_qu_id": product_qu_id,
        "note": note,
        "section_id": section_id,
    }
    payload.update({key: value for key, value in optional.items() if value is not None})
    created = await GenericObjectsService(session).create_entity("meal_plan", payload)
    entry = await session.get(MealPlanEntry, int(created["created_object_id"]))
    assert entry is not None
    return _meal_entry(entry)


@tool("RECIPES_MEALPLAN")
async def meal_plan_nutrition_totals(session: AsyncSession, start: str, end: str) -> dict[str, Any]:
    """Sum nutrition over meal plan entries from start to end (ISO dates, inclusive).

    The result has totals per day and per entry, with missing data reported explicitly.
    """
    result = await NutritionTotalsService(session).meal_plan(
        date.fromisoformat(start), date.fromisoformat(end)
    )
    return result.model_dump(mode="json")


@tool("SHOPPINGLIST")
async def shopping_lists_list(session: AsyncSession) -> list[dict[str, Any]]:
    """List shopping lists with their ids, names, and item counts."""
    return await ShoppingService(session).lists()


@tool("SHOPPINGLIST")
async def shopping_list_get(
    session: AsyncSession, shopping_list_id: int = DEFAULT_SHOPPING_LIST_ID
) -> dict[str, Any]:
    """Get a shopping list with its items. The default list is id 1; see shopping_lists_list."""
    return await ShoppingService(session).get_list(shopping_list_id)


@tool("SHOPPINGLIST_ITEMS_ADD", write=True)
async def shopping_list_add(
    session: AsyncSession,
    product_id: int,
    amount: float = 1,
    shopping_list_id: int = DEFAULT_SHOPPING_LIST_ID,
    note: str | None = None,
) -> dict[str, Any]:
    """Add a product to a shopping list. The default list is id 1; see shopping_lists_list."""
    return await ShoppingService(session).add_item(
        product_id,
        Decimal(str(amount)),
        shopping_list_id=shopping_list_id,
        note=note,
    )


@tool("RECIPES")
async def recipes_search(session: AsyncSession, query: str) -> list[dict[str, Any]]:
    service = RecipesService(session)
    rows = await service.search(query)
    return [service.serialize(row) for row in rows]


@tool("STOCK_CONSUME", write=True)
async def recipe_consume(
    session: AsyncSession,
    actor: Actor,
    recipe_id: int,
    servings: float | None = None,
) -> dict[str, Any]:
    """Consume the stock needed for a recipe. The default is the recipe's desired servings."""
    return await RecipesService(session).consume(
        actor,
        recipe_id,
        servings=_decimal(servings),
    )


@tool("RECIPES")
async def recipe_fulfillment(
    session: AsyncSession,
    recipe_id: int,
    servings: float | None = None,
) -> dict[str, Any]:
    """Report whether stock covers a recipe, with the need and the stock per ingredient."""
    return await RecipesService(session).fulfillment(
        recipe_id,
        servings=_decimal(servings),
    )


@tool("RECIPES")
async def recipe_nutrition_totals(
    session: AsyncSession,
    recipe_id: int,
    servings: float | None = None,
) -> dict[str, Any]:
    """Sum nutrition over a recipe's ingredients, nested recipes included.

    Ingredients with no nutrition record or no unit conversion are listed
    explicitly and are not counted as zero.
    """
    result = await NutritionTotalsService(session).recipe(recipe_id, _decimal(servings))
    return result.model_dump(mode="json")


@tool("STOCK")
async def nutrition_get(
    session: AsyncSession,
    product_id: int,
    barcode: str | None = None,
) -> dict[str, Any] | None:
    record = await NutritionService(session).get(product_id, barcode=barcode)
    return record.model_dump(mode="json") if record else None


@tool("STOCK", write=True)
async def nutrition_propose_update(
    session: AsyncSession,
    actor: Actor,
    payload: dict[str, Any],
) -> dict[str, Any]:
    proposal = NutritionProposeRequest.model_validate(payload)
    view = await NutritionService(session).propose(actor, proposal)
    return view.model_dump(mode="json")


@tool("STOCK")
async def nutrition_proposals_list(
    session: AsyncSession,
    status: str | None = "pending",
    product_id: int | None = None,
) -> list[dict[str, Any]]:
    """List nutrition proposals. Status is pending, approved, rejected, expired, or conflict.

    Pass status null to list every status.
    """
    views = await NutritionService(session).list_proposals(
        status=ProposalStatus(status) if status is not None else None,
        product_id=product_id,
    )
    return [view.model_dump(mode="json") for view in views]


@tool("MASTER_DATA_EDIT", write=True)
async def nutrition_proposal_reject(
    session: AsyncSession,
    actor: Actor,
    proposal_id: int,
    reason: str | None = None,
) -> dict[str, Any]:
    """Reject a pending nutrition proposal."""
    view = await NutritionService(session).reject(actor, proposal_id, reason=reason)
    return view.model_dump(mode="json")


@tool("MASTER_DATA_EDIT", write=True)
async def nutrition_commit_update(
    session: AsyncSession,
    actor: Actor,
    proposal_id: int,
) -> dict[str, Any]:
    record = await NutritionService(session).commit(actor, proposal_id)
    return record.model_dump(mode="json")


@tool("MASTER_DATA_EDIT", write=True)
async def nutrition_upsert(
    session: AsyncSession,
    actor: Actor,
    product_id: int,
    payload: dict[str, Any],
) -> dict[str, Any]:
    body = NutritionUpsertRequest.model_validate(payload)
    record = await NutritionService(session).upsert(actor, product_id, body)
    return record.model_dump(mode="json")


@tool("STOCK", write=True)
async def nutrition_attach_evidence(
    session: AsyncSession,
    actor: Actor,
    product_id: int,
    source_type: str,
    photo_path: str | None = None,
    external_url: str | None = None,
    barcode: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    await NutritionService(session).get(product_id, barcode=barcode)
    view = await EvidenceService(session).attach(
        actor,
        product_id,
        source_type=source_type,
        photo_path=photo_path,
        external_url=external_url,
        barcode=barcode,
        notes=notes,
    )
    if view is None:
        return {"attached": False, "reason": "no current nutrition record"}
    return {"attached": True, "evidence_id": view.id, "revision": view.revision}
