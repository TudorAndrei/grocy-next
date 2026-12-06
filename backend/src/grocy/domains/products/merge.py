"""Merge one product into another (Grocy's StockService::MergeProducts)."""

import json
from decimal import Decimal
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from grocy.core.errors import GrocyError
from grocy.db.models.catalog import Product
from grocy.db.models.household import Chore
from grocy.db.models.mealplan import MealPlanEntry
from grocy.db.models.nutrition import NutritionProposal, NutritionRevision, ProductNutrition
from grocy.db.models.recipes import Recipe, RecipePosition
from grocy.db.models.shopping import ShoppingListItem
from grocy.db.models.stock import StockEntry, StockLog
from grocy.db.models.units import QuantityUnitConversion
from grocy.domains.products.service import ProductsService
from grocy.domains.units.service import UnitsService


async def merge_products(session: AsyncSession, keep_id: int, remove_id: int) -> None:
    """Grocy's MergeProducts: move every reference of one product to another, then delete it."""
    if keep_id == remove_id:
        raise GrocyError("keep and remove product must differ", code="invalid_merge")
    products = ProductsService(session)
    keep = await products.get_active(keep_id)
    remove = await products.get_active(remove_id)
    factor = await UnitsService(session).cached_factor_or_one(
        remove.id, remove.qu_id_stock, keep.qu_id_stock
    )
    keep_barcodes = {b.barcode for b in keep.barcodes}
    for barcode in list(remove.barcodes):
        if barcode.barcode in keep_barcodes:
            await session.delete(barcode)
        else:
            barcode.product_id = keep.id
            keep_barcodes.add(barcode.barcode)
    await session.execute(
        update(StockEntry)
        .where(StockEntry.product_id == remove.id)
        .values(product_id=keep.id, amount=StockEntry.amount * factor)
    )
    await session.execute(
        update(StockLog)
        .where(StockLog.product_id == remove.id)
        .values(product_id=keep.id, amount=StockLog.amount * factor)
    )
    await session.execute(
        update(Recipe).where(Recipe.product_id == remove.id).values(product_id=keep.id)
    )
    await session.execute(
        update(Product)
        .where(Product.parent_product_id == remove.id)
        .values(parent_product_id=keep.id)
    )
    await session.execute(
        update(Chore)
        .where(Chore.product_id == remove.id)
        .values(product_id=keep.id, product_amount=Chore.product_amount * factor)
    )
    for log in (
        await session.scalars(
            select(StockLog).where(StockLog.product_id == keep.id, StockLog.undo_data.is_not(None))
        )
    ).all():
        data = json.loads(log.undo_data or "{}")
        for name in ("before", "after"):
            snapshot = data.get(name)
            if snapshot and snapshot["product_id"] == remove.id:
                snapshot["product_id"] = keep.id
                snapshot["amount"] = float(Decimal(str(snapshot["amount"])) * factor)
        log.undo_data = json.dumps(data)
    for model in (
        ShoppingListItem,
        RecipePosition,
        ProductNutrition,
        NutritionProposal,
        NutritionRevision,
        MealPlanEntry,
        QuantityUnitConversion,
    ):
        values: dict[str, Any] = {"product_id": keep.id}
        if model in (ShoppingListItem, RecipePosition):
            values["amount"] = model.amount * factor
        elif model is MealPlanEntry:
            values["product_amount"] = model.product_amount * factor
        await session.execute(update(model).where(model.product_id == remove.id).values(**values))
    try:
        await session.delete(remove)
        await session.flush()
    except IntegrityError as error:
        message = str(error.orig) if error.orig else str(error)
        if "Blocked merge" in message or "ABORT" in message.upper():
            raise GrocyError(
                message.split(":", 1)[-1].strip(), status_code=400, code=None
            ) from error
        raise
