"""Nutrition totals for recipes and meal plans, summed over ingredient amounts.

Each product has a nutrition record per basis (per `basis_quantity` of g, ml, or
serving). An ingredient amount is converted into the basis unit through the quantity-unit
conversion resolution (product-specific conversions first), then scaled by
`amount / basis_quantity`. A `serving` basis is read as "per one stock unit of the
product". Missing data is reported per ingredient; it is never counted as zero.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from grocy.core.errors import GrocyError, NotFoundError
from grocy.db.models.catalog import Product, QuantityUnit
from grocy.db.models.mealplan import MealPlanEntry
from grocy.db.models.nutrition import (
    CORE_NUTRIENT_FIELDS,
    EXTENDED_NUTRIENT_FIELDS,
    NUTRIENT_FIELDS,
)
from grocy.domains.nutrition.schemas import (
    Allergen,
    AllergenStatus,
    BasisUnit,
)
from grocy.domains.nutrition.service import NutritionService
from grocy.domains.recipes import ingredients as recipe_ingredients
from grocy.domains.units.service import UnitsService

MAX_MEAL_PLAN_DAYS = 366
_UNIT_NAMES = {
    BasisUnit.G: {"g", "gram", "grams", "gramme", "grammes"},
    BasisUnit.ML: {"ml", "milliliter", "milliliters", "millilitre", "millilitres"},
}
_PLACES = Decimal("0.000001")

Totals = dict[str, Decimal | None]
AllergenMap = dict[Allergen, AllergenStatus]


class IngredientStatus(StrEnum):
    OK = "ok"
    NO_NUTRITION = "no_nutrition"
    NO_CONVERSION = "no_conversion"


class IngredientNutrition(BaseModel):
    product_id: int
    product_name: str
    amount: Decimal
    qu_id: int | None
    status: IngredientStatus
    detail: str | None = None
    basis_unit: BasisUnit | None = None
    basis_quantity: Decimal | None = None
    converted_amount: Decimal | None = None
    nutrients: Totals = {}
    missing_nutrients: list[str] = []
    allergens: AllergenMap = {}


class NutritionTotals(BaseModel):
    servings: Decimal
    totals: Totals
    per_serving: Totals
    complete: bool
    ingredients: list[IngredientNutrition]
    missing_nutrition_product_ids: list[int]
    missing_conversion_product_ids: list[int]
    incomplete_nutrients: dict[str, list[int]]
    allergens: AllergenMap = {}
    unknown_allergen_product_ids: list[int] = []
    incomplete_allergens: dict[Allergen, list[int]] = {}


class RecipeNutrition(NutritionTotals):
    recipe_id: int
    recipe_name: str


class MealNutrition(BaseModel):
    entry_id: int
    day: date
    type: str
    done: bool
    label: str
    recipe_id: int | None = None
    product_id: int | None = None
    counted: bool
    complete: bool
    note: str | None = None
    nutrition: NutritionTotals | None = None


class MealPlanDayNutrition(BaseModel):
    day: date
    totals: Totals
    complete: bool
    entry_ids: list[int]
    allergens: AllergenMap = {}
    unknown_allergen_product_ids: list[int] = []


class MealPlanNutrition(BaseModel):
    start: date
    end: date
    totals: Totals
    complete: bool
    days: list[MealPlanDayNutrition]
    entries: list[MealNutrition]
    allergens: AllergenMap = {}
    unknown_allergen_product_ids: list[int] = []


def _quantize(values: Totals) -> Totals:
    return {k: None if v is None else v.quantize(_PLACES) for k, v in values.items()}


def sum_totals(parts: list[Totals]) -> Totals:
    """Sum nutrient totals; a nutrient is None only when no part supplies it."""
    result: Totals = dict.fromkeys(NUTRIENT_FIELDS)
    for part in parts:
        for name in NUTRIENT_FIELDS:
            value = part.get(name)
            if value is not None:
                result[name] = (result[name] or Decimal("0")) + value
    return result


def merge_status(statuses: list[AllergenStatus | None]) -> AllergenStatus | None:
    """Merge the statuses of one allergen; None (unknown) blocks only the `free` result."""
    if AllergenStatus.CONTAINS in statuses:
        return AllergenStatus.CONTAINS
    if AllergenStatus.MAY_CONTAIN in statuses:
        return AllergenStatus.MAY_CONTAIN
    if statuses and all(status == AllergenStatus.FREE for status in statuses):
        return AllergenStatus.FREE
    return None


def merge_allergens(parts: list[AllergenMap]) -> AllergenMap:
    merged: AllergenMap = {}
    for allergen in Allergen:
        status = merge_status([part.get(allergen) for part in parts])
        if status is not None:
            merged[allergen] = status
    return merged


class NutritionTotalsService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.nutrition = NutritionService(session)
        self.units = UnitsService(session)
        self._unit_ids: dict[BasisUnit, int | None] = {}

    async def _basis_unit_id(self, unit: BasisUnit) -> int | None:
        if unit not in self._unit_ids:
            rows = (
                (
                    await self.session.execute(
                        select(QuantityUnit).order_by(QuantityUnit.active.desc(), QuantityUnit.id)
                    )
                )
                .scalars()
                .all()
            )
            names = _UNIT_NAMES[unit]
            self._unit_ids[unit] = next(
                (
                    row.id
                    for row in rows
                    if row.name.strip().lower() in names
                    or (row.name_plural or "").strip().lower() in names
                ),
                None,
            )
        return self._unit_ids[unit]

    async def ingredient(
        self, product_id: int, amount: Decimal, qu_id: int | None
    ) -> IngredientNutrition:
        product = await self.session.get(Product, product_id)
        if product is None:
            raise NotFoundError(f"Product {product_id} not found")
        unit_id = qu_id if qu_id is not None else product.qu_id_stock
        base = IngredientNutrition(
            product_id=product.id,
            product_name=product.name,
            amount=amount,
            qu_id=unit_id,
            status=IngredientStatus.OK,
        )
        record = await self.nutrition.get(product_id)
        if record is None:
            return base.model_copy(
                update={
                    "status": IngredientStatus.NO_NUTRITION,
                    "detail": "The product has no nutrition record",
                }
            )
        if record.basis_unit == BasisUnit.SERVING:
            target: int | None = product.qu_id_stock
            target_name = "the product stock unit"
        else:
            target = await self._basis_unit_id(record.basis_unit)
            target_name = f"a '{record.basis_unit.value}' quantity unit"
        base = base.model_copy(
            update={
                "basis_unit": record.basis_unit,
                "basis_quantity": record.basis_quantity,
                "allergens": record.allergens,
            }
        )
        if target is None:
            return base.model_copy(
                update={
                    "status": IngredientStatus.NO_CONVERSION,
                    "detail": f"No {target_name} exists to convert the amount into",
                }
            )
        try:
            converted = await self.units.convert(amount, unit_id, target, product_id=product_id)
        except GrocyError as error:
            if error.code != "missing_conversion":
                raise
            return base.model_copy(
                update={"status": IngredientStatus.NO_CONVERSION, "detail": error.message}
            )
        factor = converted / record.basis_quantity
        nutrients: Totals = {}
        missing: list[str] = []
        for name, value in record.nutrients.as_dict().items():
            nutrients[name] = None if value is None else value * factor
            if value is None and name in CORE_NUTRIENT_FIELDS:
                missing.append(name)
        return base.model_copy(
            update={
                "converted_amount": converted,
                "nutrients": _quantize(nutrients),
                "missing_nutrients": missing,
            }
        )

    def _summarize(
        self, ingredients: list[IngredientNutrition], servings: Decimal
    ) -> NutritionTotals:
        usable = [row for row in ingredients if row.status == IngredientStatus.OK]
        totals = sum_totals([row.nutrients for row in usable])
        incomplete: dict[str, list[int]] = {}
        for row in usable:
            for name in row.missing_nutrients:
                incomplete.setdefault(name, []).append(row.product_id)
        # An optional nutrient nobody supplies is a null total, not a gap in the data.
        for name in EXTENDED_NUTRIENT_FIELDS:
            if totals[name] is None:
                continue
            lacking = [row.product_id for row in usable if row.nutrients.get(name) is None]
            if lacking:
                incomplete[name] = lacking
        # Allergen data needs no unit conversion. A product without a record has none: unknown.
        allergens = merge_allergens([row.allergens for row in ingredients])
        incomplete_allergens: dict[Allergen, list[int]] = {}
        for allergen in Allergen:
            if allergens.get(allergen) == AllergenStatus.CONTAINS:
                continue
            unknown = [row.product_id for row in ingredients if allergen not in row.allergens]
            if unknown:
                incomplete_allergens[allergen] = unknown
        unknown_ids = sorted({row.product_id for row in ingredients if not row.allergens})
        return NutritionTotals(
            servings=servings,
            totals=_quantize(totals),
            per_serving=_quantize(
                {k: None if v is None else v / servings for k, v in totals.items()}
            ),
            complete=len(usable) == len(ingredients),
            ingredients=ingredients,
            missing_nutrition_product_ids=sorted(
                {r.product_id for r in ingredients if r.status == IngredientStatus.NO_NUTRITION}
            ),
            missing_conversion_product_ids=sorted(
                {r.product_id for r in ingredients if r.status == IngredientStatus.NO_CONVERSION}
            ),
            incomplete_nutrients=incomplete,
            allergens=allergens,
            unknown_allergen_product_ids=unknown_ids,
            incomplete_allergens=incomplete_allergens,
        )

    async def _recipe_totals(self, recipe_id: int, servings: Decimal | None) -> RecipeNutrition:
        recipe = await recipe_ingredients.load_recipe(self.session, recipe_id)
        target, positions = await recipe_ingredients.scaled_ingredients(
            self.session, recipe, servings
        )
        ingredients = [
            await self.ingredient(pos["product_id"], pos["amount"], pos["qu_id"])
            for pos in positions
        ]
        summary = self._summarize(ingredients, target)
        return RecipeNutrition(recipe_id=recipe.id, recipe_name=recipe.name, **summary.model_dump())

    async def recipe(self, recipe_id: int, servings: Decimal | None = None) -> RecipeNutrition:
        if servings is not None and (not servings.is_finite() or servings <= 0):
            raise GrocyError("servings must be positive", status_code=422, code="invalid_amount")
        return await self._recipe_totals(recipe_id, servings)

    async def meal_plan(self, start: date, end: date) -> MealPlanNutrition:
        if end < start:
            raise GrocyError("end must not be before start", status_code=422, code="invalid_range")
        if (end - start) > timedelta(days=MAX_MEAL_PLAN_DAYS):
            raise GrocyError(
                f"The range cannot exceed {MAX_MEAL_PLAN_DAYS} days",
                status_code=422,
                code="invalid_range",
            )
        entries = (
            (
                await self.session.execute(
                    select(MealPlanEntry)
                    .where(MealPlanEntry.day >= start, MealPlanEntry.day <= end)
                    .order_by(MealPlanEntry.day, MealPlanEntry.id)
                )
            )
            .scalars()
            .all()
        )
        meals = [await self._meal(entry) for entry in entries]
        days: list[MealPlanDayNutrition] = []
        for day in sorted({meal.day for meal in meals}):
            same = [m for m in meals if m.day == day]
            days.append(
                MealPlanDayNutrition(
                    day=day,
                    totals=self._sum_meals(same),
                    complete=all(m.complete for m in same),
                    entry_ids=[m.entry_id for m in same],
                    allergens=self._meal_allergens(same),
                    unknown_allergen_product_ids=self._unknown_allergens(same),
                )
            )
        return MealPlanNutrition(
            start=start,
            end=end,
            totals=self._sum_meals(meals),
            complete=all(m.complete for m in meals),
            days=days,
            entries=meals,
            allergens=self._meal_allergens(meals),
            unknown_allergen_product_ids=self._unknown_allergens(meals),
        )

    @staticmethod
    def _sum_meals(meals: list[MealNutrition]) -> Totals:
        return _quantize(sum_totals([m.nutrition.totals for m in meals if m.nutrition]))

    @staticmethod
    def _meal_allergens(meals: list[MealNutrition]) -> AllergenMap:
        return merge_allergens([m.nutrition.allergens for m in meals if m.nutrition])

    @staticmethod
    def _unknown_allergens(meals: list[MealNutrition]) -> list[int]:
        return sorted(
            {
                product_id
                for m in meals
                if m.nutrition
                for product_id in m.nutrition.unknown_allergen_product_ids
            }
        )

    async def _meal(self, entry: MealPlanEntry) -> MealNutrition:
        meal = MealNutrition(
            entry_id=entry.id,
            day=entry.day,
            type=entry.type,
            done=bool(entry.done),
            recipe_id=entry.recipe_id,
            product_id=entry.product_id,
            label=entry.note or "",
            counted=False,
            complete=True,
            note="The entry has no recipe or product, so it adds no nutrition",
        )
        if entry.type == "recipe" and entry.recipe_id:
            recipe = await self._recipe_totals(entry.recipe_id, entry.recipe_servings)
            return meal.model_copy(
                update={
                    "label": recipe.recipe_name,
                    "counted": True,
                    "complete": recipe.complete,
                    "note": None,
                    "nutrition": NutritionTotals.model_validate(
                        recipe.model_dump(exclude={"recipe_id", "recipe_name"})
                    ),
                }
            )
        if entry.type == "product" and entry.product_id:
            row = await self.ingredient(
                entry.product_id,
                Decimal(entry.product_amount if entry.product_amount is not None else 1),
                entry.product_qu_id,
            )
            return meal.model_copy(
                update={
                    "label": row.product_name,
                    "counted": True,
                    "complete": row.status == IngredientStatus.OK,
                    "note": None,
                    "nutrition": self._summarize([row], Decimal("1")),
                }
            )
        return meal
