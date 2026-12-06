"""Grocy's generic object API: every exposed entity, its rules and its custom fields."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from grocy.compatibility.lessql import query_parameters, query_rows
from grocy.compatibility.rows import save_rows
from grocy.core.errors import GrocyError, NotFoundError
from grocy.db.models.base import Base
from grocy.db.models.catalog import (
    Location,
    Product,
    ProductBarcode,
    ProductGroup,
    QuantityUnit,
    ShoppingLocation,
)
from grocy.db.models.equipment import Equipment
from grocy.db.models.household import (
    Battery,
    BatteryChargeCycle,
    Chore,
    ChoreLog,
    Task,
    TaskCategory,
)
from grocy.db.models.mealplan import MealPlanEntry, MealPlanSection
from grocy.db.models.recipes import Recipe, RecipeNesting, RecipePosition
from grocy.db.models.settings import UserEntity, UserfieldDefinition, UserObject
from grocy.db.models.shopping import ShoppingList, ShoppingListItem
from grocy.db.models.stock import StockEntry, StockLog
from grocy.db.models.units import QuantityUnitConversion
from grocy.db.models.users import ApiKey
from grocy.db.pinned_schema import SCHEMA
from grocy.db.session_info import actor_user_id
from grocy.domains.custom_data import service as custom_data
from grocy.domains.nutrition.cleanup import delete_product_nutrition
from grocy.domains.shopping.service import ShoppingService

# Calculated entities exposed by the Grocy 4.5.0 object API.
VIEW_ENTITIES = {
    "stock_current_locations",
    "products_last_purchased",
    "products_average_price",
    "quantity_unit_conversions_resolved",
    "recipes_pos_resolved",
    "product_barcodes_view",
    "permission_hierarchy",
}
READ_ONLY_ENTITIES = VIEW_ENTITIES | {"stock_log", "stock", "chores_log", "battery_charge_cycles"}

ENTITY_MODELS: dict[str, type[Base]] = {
    "products": Product,
    "shopping_locations": ShoppingLocation,
    "userfields": UserfieldDefinition,
    "userentities": UserEntity,
    "userobjects": UserObject,
    "api_keys": ApiKey,
    "locations": Location,
    "quantity_units": QuantityUnit,
    "quantity_unit_conversions": QuantityUnitConversion,
    "product_groups": ProductGroup,
    "product_barcodes": ProductBarcode,
    "shopping_lists": ShoppingList,
    "shopping_list": ShoppingListItem,
    "recipes": Recipe,
    "recipes_pos": RecipePosition,
    "recipes_nestings": RecipeNesting,
    "meal_plan": MealPlanEntry,
    "meal_plan_sections": MealPlanSection,
    "chores": Chore,
    "tasks": Task,
    "task_categories": TaskCategory,
    "batteries": Battery,
    "equipment": Equipment,
    "chores_log": ChoreLog,
    "battery_charge_cycles": BatteryChargeCycle,
    "stock": StockEntry,
    "stock_log": StockLog,
}


@dataclass(frozen=True)
class EntityRules:
    """What GenericEntityApiController allows for one exposed entity."""

    read: bool = True
    edit: bool = True
    delete: bool = True
    # The column that userfield values of the entity reference.
    userfield_key: str = "id"
    # Product changes feed the "add missing products" shopping list rule.
    refresh_shopping: bool = False
    # grocy-next nutrition rows have no foreign key into products.
    delete_nutrition: bool = False


_READ_ONLY = EntityRules(edit=False, delete=False)
ENTITY_RULES: dict[str, EntityRules] = {
    **{name: EntityRules() for name in ENTITY_MODELS},
    **{name: _READ_ONLY for name in READ_ONLY_ENTITIES},
    "stock": EntityRules(edit=False, delete=False, userfield_key="stock_id"),
    "api_keys": EntityRules(read=False, edit=False),
    "products": EntityRules(refresh_shopping=True, delete_nutrition=True),
}
_NOT_EXPOSED = "Entity does not exist or is not exposed"


class GenericObjectsService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    @staticmethod
    def require_writable(entity: str) -> EntityRules:
        """Grocy checks this before it reads the request body; callers do the same."""
        rules = ENTITY_RULES.get(entity)
        if rules is None or not rules.edit:
            raise GrocyError(_NOT_EXPOSED, code=None)
        return rules

    @staticmethod
    def _require_readable(entity: str) -> EntityRules:
        rules = ENTITY_RULES.get(entity)
        if rules is None or not rules.read:
            raise GrocyError(_NOT_EXPOSED, code=None)
        return rules

    async def _read(self, entity: str, object_id: int | str) -> list[dict[str, Any]]:
        self._require_readable(entity)
        columns = SCHEMA["tables"].get(entity)
        projection = ",".join(f'"{name}"' for name in columns) if columns else "*"
        result = await self.session.execute(
            text(f'SELECT {projection} FROM "{entity}" WHERE id=:object_id LIMIT 1'),
            {"object_id": str(object_id)},
        )
        return [dict(row) for row in result.mappings()]

    async def read_objects(
        self, entity: str, object_id: str | None = None, query_string: bytes = b""
    ) -> dict[str, Any] | list[dict[str, Any]]:
        if object_id is not None:
            row = await self.get_entity(entity, object_id)
            key = ENTITY_RULES[entity].userfield_key
            reference = row[key] if key != "id" else object_id
            values = await custom_data.values(self.session, entity, reference)
            row["userfields"] = custom_data.field_response(values) if values else None
            return row
        rules = self._require_readable(entity)
        rows = await query_rows(
            self.session,
            entity,
            query_parameters(query_string),
            columns=SCHEMA["tables"].get(entity),
        )
        names = [
            field["name"]
            for field in await custom_data.fields(self.session, entity, columns="name")
        ]
        if names and rows:
            saved = await custom_data.values_by_object(self.session, entity)
            for row in rows:
                reference = row[rules.userfield_key]
                row["userfields"] = custom_data.field_response(
                    saved.for_fields(reference, names, missing_as_null=True)
                )
        return rows

    async def get_entity(self, entity: str, object_id: int | str) -> dict[str, Any]:
        rows = await self._read(entity, object_id)
        if not rows:
            raise NotFoundError("Object not found", code=None)
        return rows[0]

    async def _after_write(self, entity: str) -> None:
        if ENTITY_RULES[entity].refresh_shopping:
            await ShoppingService(self.session).auto_add_missing(actor_user_id(self.session))
        await self.session.commit()
        self.session.expire_all()

    async def create_entity(self, entity: str, payload: dict[str, Any]) -> dict[str, str]:
        """The caller has passed require_writable(entity)."""
        object_id = await save_rows(self.session, entity, payload)
        await self._after_write(entity)
        return {"created_object_id": object_id}

    async def update_entity(
        self, entity: str, object_id: int | str, payload: dict[str, Any]
    ) -> None:
        """The caller has passed require_writable(entity)."""
        if not await self._read(entity, object_id):
            raise GrocyError("Object not found", code=None)
        if payload:
            await save_rows(self.session, entity, payload, object_id)
        await self._after_write(entity)

    async def delete_entity(self, entity: str, object_id: int | str) -> None:
        rules = ENTITY_RULES.get(entity)
        if rules is None or not rules.delete:
            raise GrocyError("Invalid entity", code=None)
        row = (
            await self.session.execute(
                text(f'SELECT id FROM "{entity}" WHERE id=:object_id'),
                {"object_id": str(object_id)},
            )
        ).first()
        if row is None:
            raise GrocyError("Object not found", code=None)
        if rules.delete_nutrition:
            await delete_product_nutrition(self.session, row.id)
        await self.session.execute(
            text(f'DELETE FROM "{entity}" WHERE id=:object_id'), {"object_id": str(object_id)}
        )
        await self.session.commit()
        self.session.expire_all()
