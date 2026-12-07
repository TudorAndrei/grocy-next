"""Pinned Grocy 4.5.0 database contract, commit 21aa5eab218c8466f90729154cb293fffbe10c21."""

import json
from collections.abc import Iterable, Mapping
from functools import cache
from pathlib import Path
from typing import Any, Literal

from sqlalchemy.engine import Connection


def _load(name: str) -> dict[str, Any]:
    return json.loads((Path(__file__).parent / f"grocy_4_5_0_{name}.json").read_text())


SCHEMA = _load("schema")

CHECKS: dict[str, tuple[str, ...]] = {
    "batteries": ("active IN (0, 1)",),
    "battery_charge_cycles": ("undone IN (0, 1)",),
    "chores": ("period_interval > 0", "active IN (0, 1)"),
    "chores_log": ("undone IN (0, 1)", "skipped IN (0, 1)"),
    "locations": ("active IN (0, 1)",),
    "meal_plan": ("done IN (0, 1)",),
    "product_groups": ("active IN (0, 1)",),
    "products": (
        "active IN (0, 1)",
        "due_type IN (1, 2)",
        "hide_on_stock_overview IN (0, 1)",
        "should_not_be_frozen IN (0, 1)",
        "treat_opened_as_out_of_stock IN (0, 1)",
        "no_own_stock IN (0, 1)",
        "move_on_open IN (0, 1)",
        "auto_reprint_stock_label IN (0, 1)",
        "disable_open IN (0, 1)",
        "default_purchase_price_type IN (1, 2, 3)",
    ),
    "quantity_units": ("active IN (0, 1)",),
    "recipes_pos": ("round_up IN (0, 1)",),
    "shopping_locations": ("active IN (0, 1)",),
    "stock": ("open IN (0, 1)",),
    "stock_log": ("undone IN (0, 1)",),
    "task_categories": ("active IN (0, 1)",),
    "tasks": ("done IN (0, 1)",),
    "userfields": ("input_required IN (0, 1)",),
}

# Single-column links that Grocy 4.5.0 keeps without a database foreign key.
# Nutrition and custom database references are outside this list.
REFERENCES: dict[str, dict[str, str]] = {
    "products": {
        "default_consume_location_id": "locations.id",
        "location_id": "locations.id",
        "parent_product_id": "products.id",
        "product_group_id": "product_groups.id",
        "qu_id_consume": "quantity_units.id",
        "qu_id_price": "quantity_units.id",
        "qu_id_purchase": "quantity_units.id",
        "qu_id_stock": "quantity_units.id",
    },
    "product_barcodes": {"product_id": "products.id", "qu_id": "quantity_units.id"},
    "chores": {"product_id": "products.id"},
    "chores_log": {"chore_id": "chores.id"},
    "tasks": {"category_id": "task_categories.id"},
    "battery_charge_cycles": {"battery_id": "batteries.id"},
    "meal_plan": {
        "product_id": "products.id",
        "product_qu_id": "quantity_units.id",
        "recipe_id": "recipes.id",
        "section_id": "meal_plan_sections.id",
    },
    "recipes": {"product_id": "products.id"},
    "recipes_pos": {
        "product_id": "products.id",
        "qu_id": "quantity_units.id",
        "recipe_id": "recipes.id",
    },
    "recipes_nestings": {"includes_recipe_id": "recipes.id", "recipe_id": "recipes.id"},
    "userobjects": {"userentity_id": "userentities.id"},
    "shopping_list": {
        "product_id": "products.id",
        "qu_id": "quantity_units.id",
        "shopping_list_id": "shopping_lists.id",
    },
    "stock": {"location_id": "locations.id", "product_id": "products.id"},
    "stock_log": {
        "location_id": "locations.id",
        "product_id": "products.id",
        "recipe_id": "recipes.id",
    },
    "quantity_unit_conversions": {
        "from_qu_id": "quantity_units.id",
        "product_id": "products.id",
        "to_qu_id": "quantity_units.id",
    },
}


@cache
def column_rules() -> dict[str, dict[str, dict[str, Any]]]:
    """Native nullability, default, and storage declaration of each column."""
    data = _load("columns")
    return {
        name: {**columns, **data["extensions"].get(name, {})}
        for name, columns in data["columns"].items()
    }


def storage_affinity(declaration: str) -> str:
    declaration = declaration.upper()
    if "INT" in declaration:
        return "INTEGER"
    if any(name in declaration for name in ("CHAR", "CLOB", "TEXT")):
        return "TEXT"
    if not declaration or "BLOB" in declaration:
        return "BLOB"
    if any(name in declaration for name in ("REAL", "FLOA", "DOUB")):
        return "REAL"
    return "NUMERIC"


def replace_objects(
    connection: Connection, kind: Literal["VIEW", "TRIGGER"], definitions: Mapping[str, str]
) -> None:
    """Drop each named object, then create all of them in the given order."""
    for name in definitions:
        connection.exec_driver_sql(f'DROP {kind} IF EXISTS "{name}"')
    for statement in definitions.values():
        connection.exec_driver_sql(statement)


def install_compatibility_views(connection: Connection) -> None:
    """The calculated views of revisions 0007 and 0010."""
    replace_objects(connection, "VIEW", _load("views")["views"])


def install_reference_triggers(connection: Connection) -> None:
    replace_objects(connection, "TRIGGER", _load("reference_triggers")["triggers"])


def install_userfield_triggers(connection: Connection) -> None:
    replace_objects(connection, "TRIGGER", _load("userfield_triggers")["triggers"])


def install_native_logic(connection: Connection) -> None:
    """Install native views and triggers in source order, and keep custom triggers."""
    custom_triggers = [
        (name, statement)
        for name, statement in connection.exec_driver_sql(
            "SELECT name,sql FROM sqlite_master WHERE type='trigger' ORDER BY rowid"
        )
        if name not in SCHEMA["triggers"]
    ]
    replace_objects(connection, "VIEW", SCHEMA["views"])
    replace_objects(connection, "TRIGGER", SCHEMA["triggers"])
    remaining = set(
        connection.exec_driver_sql("SELECT name FROM sqlite_master WHERE type='trigger'").scalars()
    )
    for name, statement in custom_triggers:
        if name not in remaining:
            connection.exec_driver_sql(statement)


def legacy_field_ids(
    definitions: Iterable[tuple[str | None, str | None, int]],
    keys: Iterable[tuple[str | None, str | None]],
) -> dict[tuple[str, str], int]:
    """Map legacy field names to stable IDs without binding orphan values to a new field."""
    mapping = {}
    minimum = 0
    for entity, name, field_id in definitions:
        mapping.setdefault((entity or "", name or ""), field_id)
        minimum = min(minimum, field_id)
    for key in sorted({(entity or "", name or "") for entity, name in keys}):
        if key not in mapping:
            minimum -= 1
            mapping[key] = minimum
    return mapping
