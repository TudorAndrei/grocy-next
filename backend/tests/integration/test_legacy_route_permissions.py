"""The permission that each legacy /api route and method needs, as one literal table.

Each route is called once without credentials and once as an administrator while every
permission check is recorded. "login" means a signed-in user with no permission; else
the entry lists the permissions in check order. Routes with LegacyActor take theirs from
the path table in api/permissions.py; the other routes check in the handler.
"""

import re

import pytest
from fastapi.routing import iter_route_contexts

from grocy.core.actor import Actor

EXPECTED = {
    "DELETE /api/files/{group}/{file_name}": "login",
    "DELETE /api/objects/{entity}/{object_id} api_keys": "login",
    "DELETE /api/objects/{entity}/{object_id} batteries": "MASTER_DATA_EDIT",
    "DELETE /api/objects/{entity}/{object_id} battery_charge_cycles": "BATTERIES",
    "DELETE /api/objects/{entity}/{object_id} chores": "MASTER_DATA_EDIT",
    "DELETE /api/objects/{entity}/{object_id} chores_log": "CHORES",
    "DELETE /api/objects/{entity}/{object_id} equipment": "EQUIPMENT",
    "DELETE /api/objects/{entity}/{object_id} meal_plan": "RECIPES_MEALPLAN",
    "DELETE /api/objects/{entity}/{object_id} meal_plan_sections": "MASTER_DATA_EDIT",
    "DELETE /api/objects/{entity}/{object_id} permission_hierarchy": "login",
    "DELETE /api/objects/{entity}/{object_id} products": "MASTER_DATA_EDIT",
    "DELETE /api/objects/{entity}/{object_id} recipes": "RECIPES",
    "DELETE /api/objects/{entity}/{object_id} recipes_nestings": "RECIPES",
    "DELETE /api/objects/{entity}/{object_id} recipes_pos": "RECIPES",
    "DELETE /api/objects/{entity}/{object_id} shopping_list": "SHOPPINGLIST_ITEMS_DELETE",
    "DELETE /api/objects/{entity}/{object_id} shopping_lists": "SHOPPINGLIST_ITEMS_DELETE",
    "DELETE /api/objects/{entity}/{object_id} task_categories": "MASTER_DATA_EDIT",
    "DELETE /api/objects/{entity}/{object_id} tasks": "MASTER_DATA_EDIT",
    "DELETE /api/user/settings/{setting_key}": "login",
    "DELETE /api/users/{user_id}": "USERS_EDIT",
    "GET /api/batteries": "login",
    "GET /api/batteries/{battery_id}": "login",
    "GET /api/batteries/{battery_id}/printlabel": "login",
    "GET /api/calendar/ical": "login",
    "GET /api/calendar/ical/sharing-link": "login",
    "GET /api/chores": "login",
    "GET /api/chores/{chore_id}": "login",
    "GET /api/chores/{chore_id}/printlabel": "login",
    "GET /api/files/{group}/{file_name}": "login",
    "GET /api/health": "public",
    "GET /api/objects/{entity} api_keys": "login",
    "GET /api/objects/{entity} batteries": "login",
    "GET /api/objects/{entity} battery_charge_cycles": "login",
    "GET /api/objects/{entity} chores": "login",
    "GET /api/objects/{entity} chores_log": "login",
    "GET /api/objects/{entity} equipment": "login",
    "GET /api/objects/{entity} meal_plan": "login",
    "GET /api/objects/{entity} meal_plan_sections": "login",
    "GET /api/objects/{entity} permission_hierarchy": "login",
    "GET /api/objects/{entity} products": "login",
    "GET /api/objects/{entity} recipes": "login",
    "GET /api/objects/{entity} recipes_nestings": "login",
    "GET /api/objects/{entity} recipes_pos": "login",
    "GET /api/objects/{entity} shopping_list": "login",
    "GET /api/objects/{entity} shopping_lists": "login",
    "GET /api/objects/{entity} task_categories": "login",
    "GET /api/objects/{entity} tasks": "login",
    "GET /api/objects/{entity}/{object_id} api_keys": "login",
    "GET /api/objects/{entity}/{object_id} batteries": "login",
    "GET /api/objects/{entity}/{object_id} battery_charge_cycles": "login",
    "GET /api/objects/{entity}/{object_id} chores": "login",
    "GET /api/objects/{entity}/{object_id} chores_log": "login",
    "GET /api/objects/{entity}/{object_id} equipment": "login",
    "GET /api/objects/{entity}/{object_id} meal_plan": "login",
    "GET /api/objects/{entity}/{object_id} meal_plan_sections": "login",
    "GET /api/objects/{entity}/{object_id} permission_hierarchy": "login",
    "GET /api/objects/{entity}/{object_id} products": "login",
    "GET /api/objects/{entity}/{object_id} recipes": "login",
    "GET /api/objects/{entity}/{object_id} recipes_nestings": "login",
    "GET /api/objects/{entity}/{object_id} recipes_pos": "login",
    "GET /api/objects/{entity}/{object_id} shopping_list": "login",
    "GET /api/objects/{entity}/{object_id} shopping_lists": "login",
    "GET /api/objects/{entity}/{object_id} task_categories": "login",
    "GET /api/objects/{entity}/{object_id} tasks": "login",
    "GET /api/openapi/specification": "login",
    "GET /api/print/shoppinglist/thermal": "SHOPPINGLIST",
    "GET /api/recipes/fulfillment": "login",
    "GET /api/recipes/{recipe_id}/fulfillment": "login",
    "GET /api/recipes/{recipe_id}/printlabel": "login",
    "GET /api/stock": "login",
    "GET /api/stock/barcodes/external-lookup/{barcode}": "MASTER_DATA_EDIT",
    "GET /api/stock/bookings/{booking_id}": "login",
    "GET /api/stock/entry/{entry_id}": "login",
    "GET /api/stock/entry/{entry_id}/printlabel": "login",
    "GET /api/stock/locations/{location_id}/entries": "login",
    "GET /api/stock/products/by-barcode/{barcode}": "login",
    "GET /api/stock/products/{product_id}": "login",
    "GET /api/stock/products/{product_id}/entries": "login",
    "GET /api/stock/products/{product_id}/locations": "login",
    "GET /api/stock/products/{product_id}/price-history": "login",
    "GET /api/stock/products/{product_id}/printlabel": "login",
    "GET /api/stock/transactions/{transaction_id}": "login",
    "GET /api/stock/volatile": "login",
    "GET /api/system/config": "login",
    "GET /api/system/db-changed-time": "login",
    "GET /api/system/info": "login",
    "GET /api/system/localization-strings": "login",
    "GET /api/system/time": "login",
    "GET /api/tasks": "login",
    "GET /api/user": "login",
    "GET /api/user/settings": "login",
    "GET /api/user/settings/{setting_key}": "login",
    "GET /api/userfields/{entity}/{object_id}": "login",
    "GET /api/users": "USERS_READ",
    "GET /api/users/{user_id}/permissions": "ADMIN",
    "HEAD /api/files/{group}/{file_name}": "login",
    "POST /api/batteries/charge-cycles/{charge_cycle_id}/undo": "BATTERIES_UNDO_CHARGE_CYCLE",
    "POST /api/batteries/{battery_id}/charge": "BATTERIES_TRACK_CHARGE_CYCLE",
    "POST /api/chores/executions/calculate-next-assignments": "login",
    "POST /api/chores/executions/{execution_id}/undo": "CHORE_UNDO_EXECUTION",
    "POST /api/chores/{chore_id_to_keep}/merge/{chore_id_to_remove}": "MASTER_DATA_EDIT",
    "POST /api/chores/{chore_id}/execute": "CHORE_TRACK_EXECUTION",
    "POST /api/objects/{entity} api_keys": "MASTER_DATA_EDIT",
    "POST /api/objects/{entity} batteries": "MASTER_DATA_EDIT",
    "POST /api/objects/{entity} battery_charge_cycles": "BATTERIES",
    "POST /api/objects/{entity} chores": "MASTER_DATA_EDIT",
    "POST /api/objects/{entity} chores_log": "CHORES",
    "POST /api/objects/{entity} equipment": "EQUIPMENT",
    "POST /api/objects/{entity} meal_plan": "RECIPES_MEALPLAN",
    "POST /api/objects/{entity} meal_plan_sections": "MASTER_DATA_EDIT",
    "POST /api/objects/{entity} permission_hierarchy": "login",
    "POST /api/objects/{entity} products": "MASTER_DATA_EDIT",
    "POST /api/objects/{entity} recipes": "RECIPES",
    "POST /api/objects/{entity} recipes_nestings": "RECIPES",
    "POST /api/objects/{entity} recipes_pos": "RECIPES",
    "POST /api/objects/{entity} shopping_list": "SHOPPINGLIST_ITEMS_ADD",
    "POST /api/objects/{entity} shopping_lists": "SHOPPINGLIST_ITEMS_ADD",
    "POST /api/objects/{entity} task_categories": "MASTER_DATA_EDIT",
    "POST /api/objects/{entity} tasks": "MASTER_DATA_EDIT",
    "POST /api/recipes/{recipe_id}/add-not-fulfilled-products-to-shoppinglist": (
        "SHOPPINGLIST_ITEMS_ADD"
    ),
    "POST /api/recipes/{recipe_id}/consume": "STOCK_CONSUME",
    "POST /api/recipes/{recipe_id}/copy": "login",
    "POST /api/stock/bookings/{booking_id}/undo": "STOCK_EDIT",
    "POST /api/stock/products/by-barcode/{barcode}/add": "STOCK_PURCHASE",
    "POST /api/stock/products/by-barcode/{barcode}/consume": "STOCK_CONSUME",
    "POST /api/stock/products/by-barcode/{barcode}/inventory": "STOCK_INVENTORY",
    "POST /api/stock/products/by-barcode/{barcode}/open": "STOCK_OPEN",
    "POST /api/stock/products/by-barcode/{barcode}/transfer": "STOCK_TRANSFER",
    "POST /api/stock/products/{product_id_to_keep}/merge/{product_id_to_remove}": "STOCK_EDIT",
    "POST /api/stock/products/{product_id}/add": "STOCK_PURCHASE",
    "POST /api/stock/products/{product_id}/consume": "STOCK_CONSUME",
    "POST /api/stock/products/{product_id}/inventory": "STOCK_INVENTORY",
    "POST /api/stock/products/{product_id}/open": "STOCK_OPEN",
    "POST /api/stock/products/{product_id}/transfer": "STOCK_TRANSFER",
    "POST /api/stock/shoppinglist/add-expired-products": "SHOPPINGLIST_ITEMS_ADD",
    "POST /api/stock/shoppinglist/add-missing-products": "SHOPPINGLIST_ITEMS_ADD",
    "POST /api/stock/shoppinglist/add-overdue-products": "SHOPPINGLIST_ITEMS_ADD",
    "POST /api/stock/shoppinglist/add-product": "SHOPPINGLIST_ITEMS_ADD",
    "POST /api/stock/shoppinglist/clear": "SHOPPINGLIST_ITEMS_DELETE",
    "POST /api/stock/shoppinglist/remove-product": "SHOPPINGLIST_ITEMS_DELETE",
    "POST /api/stock/transactions/{transaction_id}/undo": "STOCK_EDIT",
    "POST /api/system/log-missing-localization": "login",
    "POST /api/tasks/{task_id}/complete": "TASKS_MARK_COMPLETED",
    "POST /api/tasks/{task_id}/undo": "TASKS_UNDO_EXECUTION",
    "POST /api/users": "USERS_CREATE",
    "POST /api/users/{user_id}/permissions": "ADMIN",
    "PUT /api/files/{group}/{file_name}": "login",
    "PUT /api/objects/{entity}/{object_id} api_keys": "MASTER_DATA_EDIT",
    "PUT /api/objects/{entity}/{object_id} batteries": "MASTER_DATA_EDIT",
    "PUT /api/objects/{entity}/{object_id} battery_charge_cycles": "BATTERIES",
    "PUT /api/objects/{entity}/{object_id} chores": "MASTER_DATA_EDIT",
    "PUT /api/objects/{entity}/{object_id} chores_log": "CHORES",
    "PUT /api/objects/{entity}/{object_id} equipment": "EQUIPMENT",
    "PUT /api/objects/{entity}/{object_id} meal_plan": "RECIPES_MEALPLAN",
    "PUT /api/objects/{entity}/{object_id} meal_plan_sections": "MASTER_DATA_EDIT",
    "PUT /api/objects/{entity}/{object_id} permission_hierarchy": "login",
    "PUT /api/objects/{entity}/{object_id} products": "MASTER_DATA_EDIT",
    "PUT /api/objects/{entity}/{object_id} recipes": "RECIPES",
    "PUT /api/objects/{entity}/{object_id} recipes_nestings": "RECIPES",
    "PUT /api/objects/{entity}/{object_id} recipes_pos": "RECIPES",
    "PUT /api/objects/{entity}/{object_id} shopping_list": "SHOPPINGLIST_ITEMS_ADD",
    "PUT /api/objects/{entity}/{object_id} shopping_lists": "SHOPPINGLIST_ITEMS_ADD",
    "PUT /api/objects/{entity}/{object_id} task_categories": "MASTER_DATA_EDIT",
    "PUT /api/objects/{entity}/{object_id} tasks": "MASTER_DATA_EDIT",
    "PUT /api/stock/entry/{entry_id}": "STOCK_EDIT",
    "PUT /api/user/settings/{setting_key}": "login",
    "PUT /api/userfields/{entity}/{object_id}": "MASTER_DATA_EDIT",
    "PUT /api/users/{user_id}": "USERS_EDIT",
    "PUT /api/users/{user_id} (own user)": "USERS_EDIT_SELF",
    "PUT /api/users/{user_id}/permissions": "ADMIN",
}

# Object routes need a permission per entity.
_ENTITIES = (
    "api_keys",
    "batteries",
    "battery_charge_cycles",
    "chores",
    "chores_log",
    "equipment",
    "meal_plan",
    "meal_plan_sections",
    "permission_hierarchy",
    "products",
    "recipes",
    "recipes_nestings",
    "recipes_pos",
    "shopping_list",
    "shopping_lists",
    "task_categories",
    "tasks",
)
_ADMIN_USER_ID = "1"
# A seeded barcode: Grocy resolves the barcode before it checks the permission.
_PATH_VALUES = {"barcode": "4006381333931"}
_VARIANTS = {
    "PUT /api/users/{user_id} (own user)": ("PUT", f"/api/users/{_ADMIN_USER_ID}"),
}


def _requests(app) -> list[tuple[str, str, str]]:
    def path(template: str, entity: str = "products") -> str:
        template = template.replace("{entity}", entity)
        return re.sub(
            r"\{([^}]+)\}", lambda name: _PATH_VALUES.get(name.group(1), "999999"), template
        )

    requests = []
    for route in iter_route_contexts(app.router.routes):
        if not route.path or not route.path.startswith("/api/") or not route.methods:
            continue
        if route.path.startswith("/api/v2"):
            continue
        for method in route.methods:
            key = f"{method} {route.path}"
            if route.path.startswith("/api/objects/{entity}"):
                requests += [
                    (f"{key} {entity}", method, path(route.path, entity)) for entity in _ENTITIES
                ]
            else:
                requests.append((key, method, path(route.path)))
    requests += [(key, *request) for key, request in _VARIANTS.items()]
    return sorted(requests)


@pytest.fixture
def recorded(monkeypatch) -> list[str]:
    checked: list[str] = []
    require = Actor.require

    def record(actor: Actor, permission: str) -> None:
        if permission and permission not in checked:
            checked.append(permission)
        require(actor, permission)

    monkeypatch.setattr(Actor, "require", record)
    return checked


def test_every_legacy_route_checks_its_permission(client, api_headers, recorded):
    actual = {}
    for key, method, path in _requests(client.app):
        if client.request(method, path).status_code != 401:
            actual[key] = "public"
            continue
        recorded.clear()
        # An empty JSON body passes the Content-Type check that some handlers make first.
        body = {} if method not in {"GET", "HEAD"} else None
        client.request(method, path, headers=api_headers, json=body)
        actual[key] = " + ".join(recorded) or "login"
    assert actual == EXPECTED
