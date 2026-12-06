from __future__ import annotations

import uuid
from decimal import ROUND_CEILING, Decimal
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from grocy.compatibility.input import database_error, database_errors
from grocy.compatibility.php import loose_equals, numeric_value, php_error, php_string, type_name
from grocy.core.actor import Actor
from grocy.core.errors import GrocyError, NotFoundError
from grocy.core.php_values import empty
from grocy.db import rows as db
from grocy.db.models.mealplan import MealPlanEntry
from grocy.db.models.recipes import Recipe, RecipeNesting, RecipePosition
from grocy.db.models.shopping import ShoppingListItem
from grocy.db.types import database_time
from grocy.domains.products.service import ProductsService
from grocy.domains.recipes.shadow import SHADOW_RECIPE_TYPE, shadow_meal_id
from grocy.domains.shopping import restock
from grocy.domains.shopping.service import (
    DEFAULT_SHOPPING_LIST_ID,
    Existing,
    ShoppingService,
    round_amount,
)
from grocy.domains.stock import records
from grocy.domains.stock.bookings import StockBookings
from grocy.domains.stock.reads import StockReads
from grocy.domains.stock.records import ordered_entries
from grocy.domains.stock.types import TransactionType
from grocy.domains.units.service import UnitsService


def _decimal(value: Any) -> Decimal:
    return Decimal(str(numeric_value(value)))


def _without_code(error: GrocyError) -> GrocyError:
    """Grocy's API answers a booking error with its message only."""
    return GrocyError(
        error.message, status_code=error.status_code, code=None, details=error.details
    )


class RecipesService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.products = ProductsService(session)
        self.units = UnitsService(session)
        self.shopping = ShoppingService(session)

    async def get(self, recipe_id: int) -> Recipe:
        stmt = select(Recipe).options(selectinload(Recipe.positions)).where(Recipe.id == recipe_id)
        recipe = (await self.session.execute(stmt)).scalars().first()
        if recipe is None:
            raise NotFoundError(f"Recipe {recipe_id} not found")
        return recipe

    async def create(
        self,
        name: str,
        *,
        description: str | None = None,
        base_servings: Decimal = Decimal("1"),
        positions: list[dict] | None = None,
    ) -> Recipe:
        if not name.strip() or base_servings <= 0:
            raise GrocyError("Name and positive servings are required")
        recipe = Recipe(
            name=name,
            description=description,
            base_servings=base_servings,
            desired_servings=base_servings,
        )
        self.session.add(recipe)
        await self.session.flush()
        for pos in positions or []:
            try:
                product = await self.products.get(int(pos["product_id"]))
                amount = Decimal(str(pos["amount"]))
                qu_id = int(pos["qu_id"])
                price_factor = Decimal(str(pos.get("price_factor", 1)))
                if not amount.is_finite() or amount <= 0:
                    raise ValueError("Invalid amount")
                if not price_factor.is_finite() or price_factor < 0:
                    raise ValueError("Invalid price factor")
                stored_amount = amount
                if not pos.get("only_check_single_unit_in_stock"):
                    stored_amount = await self.units.convert(
                        amount, qu_id, product.qu_id_stock, product_id=product.id
                    )
                    qu_id = product.qu_id_stock
            except (KeyError, ValueError, TypeError) as exc:
                raise GrocyError(
                    "Ingredient requires a product, unit, and positive amount"
                ) from exc
            self.session.add(
                RecipePosition(
                    recipe_id=recipe.id,
                    product_id=int(pos["product_id"]),
                    amount=stored_amount,
                    qu_id=qu_id,
                    note=pos.get("note"),
                    ingredient_group=pos.get("ingredient_group"),
                    only_check_single_unit_in_stock=int(
                        bool(pos.get("only_check_single_unit_in_stock"))
                    ),
                    not_check_stock_fulfillment=int(bool(pos.get("not_check_stock_fulfillment"))),
                    round_up=int(bool(pos.get("round_up"))),
                    price_factor=price_factor,
                    variable_amount=pos.get("variable_amount"),
                )
            )
        await self.session.flush()
        return await self.get(recipe.id)

    async def fulfillment(
        self,
        recipe_id: int,
        *,
        servings: Decimal | None = None,
    ) -> dict:
        recipe = await self.get(recipe_id)
        positions = await self._stock_positions(recipe, self._scale(recipe, servings))
        return await self._fulfillment(recipe_id, positions, servings)

    async def _fulfillment(
        self, recipe_id: int, positions: list[dict], servings: Decimal | None
    ) -> dict:
        row = (
            (
                await self.session.execute(
                    text("SELECT * FROM recipes_resolved WHERE recipe_id = :recipe_id"),
                    {"recipe_id": recipe_id},
                )
            )
            .mappings()
            .one()
        )
        result = dict(row)
        details = []
        scaled_costs = Decimal("0")
        for pos in positions:
            scaled_costs += pos["cost_amount"] * pos["price"]
            details.append(
                {
                    "product_id": pos["product_id"],
                    "amount_needed": float(pos["amount"]),
                    "amount_available": float(pos["available"]),
                    "qu_id": pos["qu_id"],
                    "fulfilled": pos["available"] >= pos["check_amount"],
                }
            )
        if servings is not None:
            result["costs"] = float(scaled_costs)
            result["costs_per_serving"] = float(scaled_costs / servings)
            result["need_fulfilled"] = all(pos["fulfilled"] for pos in details)
        result["need_fulfilled"] = bool(result["need_fulfilled"])
        result["need_fulfilled_with_shopping_list"] = bool(
            result["need_fulfilled_with_shopping_list"]
        )
        result["positions"] = details
        return result

    async def consume(
        self, actor: Actor, recipe_id: int, *, servings: Decimal | None = None
    ) -> dict:
        """Consume the in-stock ingredients for `servings`, then book the produced product.

        Each ingredient's entry in `bookings` is its transaction up to that ingredient.
        """
        recipe = await self.get(recipe_id)
        positions = await self._stock_positions(recipe, self._scale(recipe, servings))
        status = await self._fulfillment(recipe_id, positions, servings)
        stock = StockBookings(self.session)
        transaction_id = uuid.uuid4().hex
        bookings = []
        for pos in positions:
            amount = min(pos["available"], pos["consume_amount"])
            if amount > 0:
                await stock.consume(
                    actor,
                    pos["product_id"],
                    amount,
                    allow_subproduct_substitution=True,
                    recipe_id=recipe_id,
                    exact_amount=True,
                    transaction_id=transaction_id,
                    require_selected_stock=True,
                )
                bookings.append(await records.transaction(self.session, transaction_id))
        await restock.after_reduction(stock, actor)
        source = recipe
        produced = servings if servings is not None else recipe.desired_servings
        if recipe.type == SHADOW_RECIPE_TYPE:
            meal = await self.session.get(MealPlanEntry, int(shadow_meal_id(recipe.name)))
            if meal is None or meal.recipe_id is None:
                raise NotFoundError("Meal plan recipe not found")
            source = await self.get(meal.recipe_id)
            produced = servings if servings is not None else meal.recipe_servings or Decimal("1")
        if source.product_id:
            await stock.purchase(
                actor,
                source.product_id,
                produced,
                price=Decimal(str(status["costs"])) / produced,
                transaction_type=TransactionType.SELF_PRODUCTION,
                exact_amount=True,
                note=source.name,
            )
        return {
            "recipe_id": recipe_id,
            "servings": float(servings if servings is not None else recipe.desired_servings),
            "bookings": bookings,
        }

    async def consume_resolved(self, actor: Actor, recipe_id: str) -> None:
        """Grocy's ConsumeRecipe: consume `recipes_pos_resolved`, then book the product.

        Grocy commits the ingredients in one transaction before it books the produced
        product, so a failing product booking keeps the consumed ingredients.
        """
        recipe = await self._recipe_row(recipe_id)
        positions = await db.rows(
            self.session,
            "SELECT * FROM recipes_pos_resolved WHERE recipe_id=:id",
            {"id": recipe_id},
        )
        stock = StockBookings(self.session)
        transaction_id = uuid.uuid4().hex
        for position in positions:
            in_stock = _decimal(position["stock_amount"])
            if not loose_equals(position["only_check_single_unit_in_stock"], 0) or in_stock <= 0:
                continue
            await stock.consume(
                actor,
                position["product_id"],
                min(in_stock, _decimal(position["recipe_amount"])),
                allow_subproduct_substitution=True,
                recipe_id=recipe["id"],
                exact_amount=True,
                transaction_id=transaction_id,
            )
        await restock.after_reduction(stock, actor)
        await self.session.commit()
        source = recipe
        amount = recipe["desired_servings"]
        if recipe["type"] == SHADOW_RECIPE_TYPE:
            meal = (
                await db.rows(
                    self.session,
                    "SELECT * FROM meal_plan WHERE id=:id",
                    {"id": shadow_meal_id(recipe["name"])},
                )
            )[0]
            source = await self._recipe_row(meal["recipe_id"])
            amount = meal["recipe_servings"]
        if empty(source["product_id"]):
            return
        product = await db.row(
            self.session, "SELECT * FROM products WHERE id=:id", {"id": source["product_id"]}
        )
        resolved = await db.row(
            self.session, "SELECT * FROM recipes_resolved WHERE recipe_id=:id", {"id": recipe_id}
        )
        assert resolved is not None
        try:
            async with database_errors(self.session):
                await StockBookings(self.session, save_each_write=True).purchase(
                    actor,
                    source["product_id"],
                    _decimal(amount),
                    price=_decimal(resolved["costs_per_serving"]),
                    transaction_type=TransactionType.SELF_PRODUCTION,
                    exact_amount=True,
                    note=source["name"],
                    stock_label_type=product["default_stock_label_type"] if product else 0,
                )
        except GrocyError as error:
            raise _without_code(error) from error

    async def _recipe_row(self, recipe_id: Any) -> dict[str, Any]:
        recipe = await db.row(self.session, "SELECT * FROM recipes WHERE id=:id", {"id": recipe_id})
        if recipe is None:
            raise GrocyError("Recipe does not exist", code=None)
        return recipe

    async def copy(self, recipe_id: str, name_format: str = "Copy of %s") -> str:
        """Grocy's CopyRecipe: the recipe, its ingredients and its nested recipes.

        Grocy saves each statement on its own, so a failing copy keeps the recipe row.
        """
        recipe = await self._recipe_row(recipe_id)
        async with database_errors(self.session):
            connection = await self.session.connection()
            created = await connection.execute(
                text(
                    "INSERT INTO recipes (name,description,picture_file_name,base_servings,"
                    "desired_servings,not_check_shoppinglist,type,product_id) "
                    "SELECT :name,description,picture_file_name,base_servings,"
                    "desired_servings,not_check_shoppinglist,type,product_id "
                    "FROM recipes WHERE id=:id"
                ),
                {"name": name_format.replace("%s", php_string(recipe["name"]), 1), "id": recipe_id},
            )
            identity = str(created.lastrowid)
            await self.session.commit()
        async with database_errors(self.session):
            connection = await self.session.connection()
            await connection.execute(
                text(
                    "INSERT INTO recipes_pos (recipe_id,product_id,amount,note,qu_id,"
                    "only_check_single_unit_in_stock,ingredient_group,"
                    "not_check_stock_fulfillment,variable_amount,price_factor) "
                    "SELECT :copy,product_id,amount,note,qu_id,only_check_single_unit_in_stock,"
                    "ingredient_group,not_check_stock_fulfillment,variable_amount,price_factor "
                    "FROM recipes_pos WHERE recipe_id=:id"
                ),
                {"copy": identity, "id": recipe_id},
            )
            await self.session.commit()
        async with database_errors(self.session):
            connection = await self.session.connection()
            await connection.execute(
                text(
                    "INSERT INTO recipes_nestings (recipe_id,includes_recipe_id,servings) "
                    "SELECT :copy,includes_recipe_id,servings FROM recipes_nestings "
                    "WHERE recipe_id=:id"
                ),
                {"copy": identity, "id": recipe_id},
            )
        return identity

    async def _available_and_price(self, product_id: int) -> tuple[Decimal, Decimal]:
        product = await self.products.get(product_id)
        entries = await ordered_entries(self.session, product_id, include_sub_products=True)
        available = Decimal("0")
        for entry in entries:
            child = await self.products.get(entry.product_id)
            available += await self.units.convert(
                entry.amount, child.qu_id_stock, product.qu_id_stock, product_id=child.id
            )
        effective = product_id
        if not await StockReads(self.session).stock_amount(product_id) and entries:
            effective = entries[0].product_id
        price = await self.session.scalar(
            text("SELECT price FROM products_current_price WHERE product_id = :id"),
            {"id": effective},
        )
        value = Decimal(str(price)) if price is not None else Decimal("0")
        if effective != product_id:
            child = await self.products.get(effective)
            factor = await self.units.convert(
                Decimal("1"), child.qu_id_stock, product.qu_id_stock, product_id=child.id
            )
            value /= factor
        return available, value

    async def _stock_positions(self, recipe: Recipe, scale: Decimal) -> list[dict]:
        grouped: dict[int, dict] = {}
        for pos in await self._expanded_positions(recipe, scale):
            product = await self.products.get(pos["product_id"])
            rounded = (
                pos["amount"].to_integral_value(rounding=ROUND_CEILING)
                if pos["round_up"]
                else pos["amount"]
            )
            try:
                factor = await self.units.convert(
                    Decimal("1"), pos["qu_id"], product.qu_id_stock, product_id=product.id
                )
            except GrocyError as exc:
                if not pos["only_check_single_unit_in_stock"] or exc.code != "missing_conversion":
                    raise
                factor = Decimal("1")
            if not pos["only_check_single_unit_in_stock"]:
                factor = Decimal("1")
            amount = rounded * factor
            check = (
                Decimal("0")
                if pos["not_check_stock_fulfillment"]
                or product.not_check_stock_fulfillment_for_recipes
                else amount
            )
            if pos.get("only_check_single_unit_in_stock") and check:
                check = Decimal("0.00000001")
            result = grouped.setdefault(
                product.id,
                {
                    "product_id": product.id,
                    "qu_id": product.qu_id_stock,
                    "amount": Decimal("0"),
                    "check_amount": Decimal("0"),
                    "consume_amount": Decimal("0"),
                    "cost_amount": Decimal("0"),
                },
            )
            result["amount"] += amount
            result["check_amount"] += check
            if not pos["only_check_single_unit_in_stock"]:
                result["consume_amount"] += amount
            result["cost_amount"] += pos["amount"] * factor * pos["price_factor"]
        for result in grouped.values():
            result["available"], result["price"] = await self._available_and_price(
                result["product_id"]
            )
        return list(grouped.values())

    async def add_missing_to_shopping_list(
        self,
        recipe_id: int,
        *,
        servings: Decimal | None = None,
        shopping_list_id: int = DEFAULT_SHOPPING_LIST_ID,
        excluded_product_ids: list[int] | None = None,
    ) -> dict:
        recipe = await self.get(recipe_id)
        await self.shopping.ensure_list(shopping_list_id)
        positions = await self._expanded_positions(recipe, self._scale(recipe, servings))
        planned: dict[int, Decimal] = {}
        for item in await self.session.scalars(select(ShoppingListItem)):
            if item.product_id is not None:
                planned[item.product_id] = planned.get(item.product_id, Decimal("0")) + item.amount
        added: list[dict] = []
        for pos in positions:
            product = await self.products.get(pos["product_id"])
            if product.id in (excluded_product_ids or []) or pos["not_check_stock_fulfillment"]:
                continue
            available, _ = await self._available_and_price(product.id)
            amount = (
                pos["amount"].to_integral_value(rounding=ROUND_CEILING)
                if pos["round_up"]
                else pos["amount"]
            )
            if pos["only_check_single_unit_in_stock"] and available > 0:
                continue
            missing = max(Decimal("0"), amount - available)
            needed = round_amount(
                missing
                - (
                    Decimal("0")
                    if recipe.not_check_shoppinglist
                    else planned.get(product.id, Decimal("0"))
                )
            )
            qu_id = product.qu_id_purchase
            if pos["only_check_single_unit_in_stock"]:
                try:
                    needed = await self.units.convert(
                        needed, pos["qu_id"], product.qu_id_stock, product_id=product.id
                    )
                except GrocyError as exc:
                    if exc.code != "missing_conversion":
                        raise
                    qu_id, needed = pos["qu_id"], missing
            if needed <= 0:
                continue
            await self.shopping.upsert_item(
                product.id,
                needed,
                shopping_list_id=shopping_list_id,
                qu_id=qu_id,
                existing=Existing.ADD,
            )
            added.append({"product_id": product.id, "amount": float(needed)})
        return {"recipe_id": recipe_id, "added": added}

    async def add_missing_resolved(self, recipe_id: str, excluded: Any) -> None:
        """Grocy's AddNotFulfilledProductsToShoppingList over `recipes_pos_resolved`.

        Grocy saves each shopping list item on its own, so a failing item keeps the
        items before it.
        """
        positions = await db.rows(
            self.session,
            "SELECT * FROM recipes_pos_resolved WHERE recipe_id=:id",
            {"id": recipe_id},
        )
        if not positions:
            return
        if loose_equals(excluded, None):
            excluded = []
        if not isinstance(excluded, (dict, list)):
            raise php_error(
                "in_array(): Argument #2 ($haystack) must be of type array, "
                + type_name(excluded)
                + " given"
            )
        excluded = list(excluded.values()) if isinstance(excluded, dict) else excluded
        recipe = await self._recipe_row(recipe_id)
        for position in positions:
            if any(loose_equals(position["product_id"], value) for value in excluded):
                continue
            product = await db.row(
                self.session, "SELECT * FROM products WHERE id=:id", {"id": position["product_id"]}
            )
            assert product is not None
            missing = _decimal(position["missing_amount"])
            order = missing
            if not loose_equals(recipe["not_check_shoppinglist"], 1):
                order -= _decimal(position["amount_on_shopping_list"])
            order = round_amount(order)
            unit = product["qu_id_purchase"]
            if loose_equals(position["only_check_single_unit_in_stock"], 1):
                factor = await self.units.cached_factor(
                    product["id"], position["qu_id"], product["qu_id_stock"]
                )
                if factor is not None:
                    order *= _decimal(factor)
                else:
                    unit, order = position["qu_id"], missing
            if order <= 0:
                continue
            try:
                await self.shopping.upsert_item(
                    product["id"],
                    order,
                    shopping_list_id=DEFAULT_SHOPPING_LIST_ID,
                    qu_id=unit,
                    existing=Existing.ADD,
                )
                await self.session.commit()
            except DBAPIError as error:
                await self.session.rollback()
                raise php_error(database_error(error).message) from error

    async def search(self, query: str, *, limit: int = 25) -> list[Recipe]:
        q = query.strip()
        if not q:
            return []
        stmt = (
            select(Recipe)
            .options(selectinload(Recipe.positions))
            .where(Recipe.name.ilike(f"%{q}%"))
            .order_by(Recipe.name)
            .limit(limit)
        )
        return list((await self.session.execute(stmt)).scalars().all())

    def serialize(self, recipe: Recipe) -> dict:
        return {
            "id": recipe.id,
            "name": recipe.name,
            "description": recipe.description,
            "base_servings": float(recipe.base_servings),
            "desired_servings": float(recipe.desired_servings),
            "type": recipe.type,
            "picture_file_name": recipe.picture_file_name,
            "not_check_shoppinglist": recipe.not_check_shoppinglist,
            "product_id": recipe.product_id,
            "row_created_timestamp": database_time(recipe.row_created_timestamp),
            "not_check_stock_fulfillment": bool(recipe.not_check_stock_fulfillment),
            "positions": [
                {
                    "id": pos.id,
                    "product_id": pos.product_id,
                    "amount": float(pos.amount),
                    "qu_id": pos.qu_id,
                    "note": pos.note,
                    "ingredient_group": pos.ingredient_group,
                    "only_check_single_unit_in_stock": pos.only_check_single_unit_in_stock,
                    "not_check_stock_fulfillment": pos.not_check_stock_fulfillment,
                    "round_up": pos.round_up,
                    "price_factor": float(pos.price_factor),
                    "variable_amount": pos.variable_amount,
                }
                for pos in recipe.positions
            ],
        }

    def _scale(self, recipe: Recipe, servings: Decimal | None) -> Decimal:
        target = servings if servings is not None else Decimal(recipe.desired_servings)
        if target <= 0 or recipe.base_servings <= 0:
            raise GrocyError("Servings must be positive", code="invalid_amount")
        base = Decimal(recipe.base_servings)
        return target / base

    async def scaled_ingredients(
        self, recipe: Recipe, servings: Decimal | None = None
    ) -> tuple[Decimal, list[dict]]:
        """Return the target servings and every ingredient, nested recipes included."""
        target = servings if servings is not None else Decimal(recipe.desired_servings)
        return target, await self._expanded_positions(recipe, self._scale(recipe, servings))

    async def _expanded_positions(self, recipe: Recipe, scale: Decimal) -> list[dict]:
        positions: list[dict] = []
        await self._collect_positions(recipe, scale, positions, stack=set())
        return positions

    async def _collect_positions(
        self,
        recipe: Recipe,
        scale: Decimal,
        out: list[dict],
        *,
        stack: set[int],
    ) -> None:
        if recipe.id in stack:
            raise GrocyError("recipe nesting cycle detected", code="recipe_cycle")
        stack.add(recipe.id)
        for pos in recipe.positions:
            out.append(
                {
                    "product_id": pos.product_id,
                    "amount": Decimal(pos.amount) * scale,
                    "qu_id": pos.qu_id,
                    "round_up": bool(pos.round_up),
                    "price_factor": Decimal(pos.price_factor),
                    "only_check_single_unit_in_stock": pos.only_check_single_unit_in_stock,
                    "not_check_stock_fulfillment": bool(
                        pos.not_check_stock_fulfillment or recipe.not_check_stock_fulfillment
                    ),
                }
            )
        nestings = (
            (
                await self.session.execute(
                    select(RecipeNesting).where(RecipeNesting.recipe_id == recipe.id)
                )
            )
            .scalars()
            .all()
        )
        for nesting in nestings:
            child = await self.get(nesting.includes_recipe_id)
            child_scale = scale * (
                Decimal(nesting.servings) / (Decimal(child.base_servings) or Decimal("1"))
            )
            await self._collect_positions(child, child_scale, out, stack=stack)
        stack.remove(recipe.id)
