"""The shopping list pages: the list view, the list and item editors, and the notes."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from grocy.compatibility.lessql import query_parameters
from grocy.compatibility.php import column_index_error, loose_equals, pdo_parameter
from grocy.core.errors import NotFoundError
from grocy.db import rows as db
from grocy.db.models.shopping import ShoppingList, ShoppingListItem
from grocy.domains.content_editor import editor_document
from grocy.domains.custom_data import service as custom_data
from grocy.domains.products import lookups
from grocy.domains.products.barcode_plugins import barcode_lookup_plugin_name
from grocy.domains.shopping.service import DEFAULT_SHOPPING_LIST_ID, ShoppingService, item_view
from grocy.domains.units.service import PICKER_COLUMNS, UnitsService


def native_list_selection(raw_query: bytes) -> tuple[Any, str | None]:
    """Keep the raw selector separately from LessQL's single PDO binding."""
    selected = query_parameters(raw_query).get("list", DEFAULT_SHOPPING_LIST_ID)
    # Explicit equality does not expand arrays to IN. array_merge renumbers
    # integer keys, and PDO accepts the exact named placeholder with one colon.
    binding = None
    if isinstance(selected, dict):
        position = 0
        for key, value in selected.items():
            if isinstance(key, int):
                valid = position == 0
                position += 1
            else:
                valid = key in {"1", ":1"}
            if not valid:
                raise column_index_error(caught=False)
            binding = pdo_parameter(value)
    else:
        binding = pdo_parameter(selected)
    return selected, binding


def notes_editor(description: str, locale: str) -> str:
    return editor_document(description, locale, label="Notes", channel="grocy-shopping-notes")


class ShoppingPages:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.shopping = ShoppingService(session)

    async def notes_editor(self, shopping_list_id: int, locale: str) -> str:
        shopping_list = await self.shopping.ensure_list(shopping_list_id)
        return await run_in_threadpool(notes_editor, shopping_list.description or "", locale)

    async def native_context(self, raw_query: bytes, locale: str) -> dict[str, Any]:
        """ShoppingList's raw PDO selection, distinct from the modern integer resource."""
        selected, binding = native_list_selection(raw_query)
        rows = await db.rows(
            self.session,
            "SELECT id,product_id,amount,note,done,qu_id FROM uihelper_shopping_list "
            "WHERE shopping_list_id=:list_id ORDER BY product_name COLLATE NOCASE",
            {"list_id": binding},
        )
        factors = await self.shopping.display_factors(binding)
        items = [item_view(row, factors[row["id"]]) for row in rows]
        lists = await self.shopping.lists()
        shopping = next((row for row in lists if loose_equals(row["id"], selected)), None)
        return {
            "list_id": selected,
            "list": shopping,
            "items": items,
            "lists": lists,
            "products": await lookups.product_choices(self.session),
            "units": await lookups.unit_choices(self.session, active_only=False),
            "notes_document": await run_in_threadpool(
                notes_editor, (shopping["description"] or "") if shopping else "", locale
            ),
        }

    async def editor(self, list_id: int | None = None) -> dict:
        shopping = None
        if list_id is not None:
            row = await self.session.get(ShoppingList, list_id)
            if row is None:
                raise NotFoundError(f"Shopping list {list_id} not found")
            shopping = {"id": row.id, "name": row.name}
        return {
            "list": shopping,
            "fields": await custom_data.fields(
                self.session, "shopping_lists", columns=custom_data.EDITOR_COLUMNS
            ),
            "values": await custom_data.values(self.session, "shopping_lists", list_id)
            if list_id is not None
            else {},
        }

    async def item_editor(self, item_id: int | None = None) -> dict:
        item = None
        if item_id is not None:
            row = await self.session.get(ShoppingListItem, item_id)
            if row is None:
                raise NotFoundError(f"Shopping item {item_id} not found")
            item = {
                "id": row.id,
                "shopping_list_id": row.shopping_list_id,
                "product_id": row.product_id,
                "amount": float(row.amount),
                "qu_id": row.qu_id,
                "note": row.note,
            }

        return {
            "item": item,
            "barcode_lookup_plugin_name": await barcode_lookup_plugin_name(),
            "lists": await self.shopping.lists(),
            "products": await lookups.product_choices(self.session),
            "units": await lookups.unit_choices(self.session, active_only=True),
            "barcodes": await lookups.product_barcodes(self.session),
            "conversions": await UnitsService(self.session).cached_conversions(
                columns=PICKER_COLUMNS
            ),
            "fields": await custom_data.fields(
                self.session, "shopping_list", columns=custom_data.EDITOR_COLUMNS
            ),
            "values": await custom_data.values(self.session, "shopping_list", item_id)
            if item_id is not None
            else {},
        }
