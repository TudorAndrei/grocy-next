"""The permission that each /api/v2 route and method needs, as one literal table.

Each route is called once without credentials and once as an administrator while every
permission check is recorded. A route is "public" when it answers without credentials,
"login" when it checks no permission, else it lists the permissions that it checks.
"""

import re

import pytest
from fastapi.routing import iter_route_contexts

from grocy.core.actor import Actor

EXPECTED = {
    "GET /api/v2/access/api-keys-context": "login",
    "GET /api/v2/access/api-keys/new": "login",
    "GET /api/v2/api-keys": "ADMIN",
    "POST /api/v2/api-keys": "ADMIN",
    "DELETE /api/v2/api-keys/{key_id}": "ADMIN",
    "GET /api/v2/batteries/journal": "login",
    "GET /api/v2/batteries/overview": "login",
    "GET /api/v2/batteries/{battery_id}/grocycode": "login",
    "GET /api/v2/calendar/context": "login",
    "GET /api/v2/calendar/events": "login",
    "GET /api/v2/chores/journal": "login",
    "GET /api/v2/chores/overview": "login",
    "GET /api/v2/chores/tracking/users": "login",
    "GET /api/v2/chores/{chore_id}/card": "login",
    "GET /api/v2/chores/{chore_id}/editor": "login",
    "GET /api/v2/chores/{chore_id}/grocycode": "login",
    "GET /api/v2/content/{entity}": "login",
    "POST /api/v2/content/{entity}/editor": "login",
    "GET /api/v2/content/{entity}/{object_id}": "login",
    "GET /api/v2/custom-data/catalog": "login",
    "GET /api/v2/custom-data/fields": "login",
    "GET /api/v2/custom-data/userobjects/{name}": "login",
    "POST /api/v2/download-links": "MASTER_DATA_EDIT + STOCK",
    "DELETE /api/v2/files/{group}/{file_name:path}": "login",
    "GET /api/v2/files/{group}/{file_name:path}": "login",
    "PUT /api/v2/files/{group}/{file_name:path}": "login",
    "GET /api/v2/localization": "public",
    "POST /api/v2/login": "public",
    "POST /api/v2/mcp/call": "login",
    "GET /api/v2/mcp/tools": "login",
    "GET /api/v2/meal-plan/calendar": "login",
    "GET /api/v2/meal-plan/nutrition": "STOCK + RECIPES_MEALPLAN",
    "POST /api/v2/meal-plan/{entry_id}/consume": "RECIPES_MEALPLAN + STOCK_CONSUME",
    "POST /api/v2/meal-plan/{entry_id}/shopping-list": "RECIPES_MEALPLAN + SHOPPINGLIST_ITEMS_ADD",
    "GET /api/v2/mealplan-sections": "login",
    "GET /api/v2/mealplan-sections/editor": "login",
    "GET /api/v2/nutrition/proposals": "STOCK",
    "POST /api/v2/nutrition/proposals": "STOCK",
    "POST /api/v2/nutrition/proposals/{proposal_id}/approve": "MASTER_DATA_EDIT",
    "GET /api/v2/nutrition/proposals/{proposal_id}/evidence": "STOCK",
    "POST /api/v2/nutrition/proposals/{proposal_id}/reject": "MASTER_DATA_EDIT",
    "GET /api/v2/products/context": "login",
    "GET /api/v2/products/form-options": "login",
    "GET /api/v2/products/native-editor": "login",
    "GET /api/v2/products/{product_id}/grocycode": "login",
    "GET /api/v2/products/{product_id}/nutrition": "STOCK",
    "PUT /api/v2/products/{product_id}/nutrition": "MASTER_DATA_EDIT",
    "GET /api/v2/products/{product_id}/nutrition/evidence": "STOCK",
    "POST /api/v2/products/{product_id}/nutrition/evidence": "MASTER_DATA_EDIT",
    "POST /api/v2/products/{product_id}/nutrition/evidence/reference": "MASTER_DATA_EDIT",
    "DELETE /api/v2/products/{product_id}/nutrition/evidence/{evidence_id}": "MASTER_DATA_EDIT",
    "GET /api/v2/products/{product_id}/nutrition/evidence/{evidence_id}": "STOCK",
    "GET /api/v2/products/{product_id}/nutrition/evidence/{evidence_id}/file": "STOCK",
    "GET /api/v2/products/{product_id}/nutrition/revisions": "STOCK",
    "POST /api/v2/products/{product_id}/nutrition/revisions/{revision}/restore": "MASTER_DATA_EDIT",
    "GET /api/v2/quantity-unit-conversions/resolved": "login",
    "POST /api/v2/recipes": "RECIPES",
    "GET /api/v2/recipes/editor": "login",
    "GET /api/v2/recipes/ingredient-editor": "login",
    "GET /api/v2/recipes/overview": "login",
    "POST /api/v2/recipes/{recipe_id}/add-not-fulfilled-products-to-shoppinglist": (
        "SHOPPINGLIST_ITEMS_ADD"
    ),
    "POST /api/v2/recipes/{recipe_id}/consume": "STOCK_CONSUME",
    "GET /api/v2/recipes/{recipe_id}/fulfillment": "RECIPES",
    "GET /api/v2/recipes/{recipe_id}/grocycode": "login",
    "GET /api/v2/recipes/{recipe_id}/nutrition": "STOCK + RECIPES",
    "GET /api/v2/recipes/{recipe_id}/view": "login",
    "GET /api/v2/settings/shopping-context": "login",
    "GET /api/v2/settings/stock-context": "login",
    "GET /api/v2/setup": "public",
    "POST /api/v2/setup": "public",
    "GET /api/v2/shopping-lists": "login",
    "GET /api/v2/shopping-lists/editor": "login",
    "POST /api/v2/shopping-lists/items": "SHOPPINGLIST + SHOPPINGLIST_ITEMS_ADD",
    "GET /api/v2/shopping-lists/items/editor": "login",
    "GET /api/v2/shopping-lists/native-context": "login",
    "GET /api/v2/shopping-lists/native-print": "login",
    "POST /api/v2/shopping-lists/native-print": "login",
    "GET /api/v2/shopping-lists/{shopping_list_id}": "login",
    "POST /api/v2/shopping-lists/{shopping_list_id}/items/{item_id}/purchase": (
        "STOCK_PURCHASE + SHOPPINGLIST_ITEMS_DELETE"
    ),
    "GET /api/v2/shopping-lists/{shopping_list_id}/notes/editor": "login",
    "GET /api/v2/shopping-lists/{shopping_list_id}/print": "login",
    "POST /api/v2/shopping-lists/{shopping_list_id}/print": "login",
    "GET /api/v2/stock/consume/editor": "login",
    "GET /api/v2/stock/entries": "login",
    "GET /api/v2/stock/entries/native-editor": "login",
    "GET /api/v2/stock/entries/{entry_id}/editor": "login",
    "GET /api/v2/stock/entries/{entry_id}/grocycode": "login",
    "GET /api/v2/stock/entries/{entry_id}/label": "login",
    "GET /api/v2/stock/inventory/editor": "login",
    "GET /api/v2/stock/journal": "login",
    "GET /api/v2/stock/journal/summary": "login",
    "GET /api/v2/stock/location-content-sheet": "login",
    "GET /api/v2/stock/overview": "login",
    "GET /api/v2/stock/purchase/editor": "login",
    "GET /api/v2/stock/reports/spendings": "login",
    "GET /api/v2/stock/transfer/editor": "login",
    "GET /api/v2/system/about": "login",
    "GET /api/v2/system/login-context": "public",
    "GET /api/v2/tasks/form-context": "login",
    "GET /api/v2/tasks/overview": "login",
    "GET /api/v2/user/permissions": "login",
    "DELETE /api/v2/user/settings": "login",
    "PUT /api/v2/user/settings": "login",
    "GET /api/v2/users/overview": "USERS_READ",
    "GET /api/v2/users/{user_id}/form-context": "USERS_EDIT",
    "GET /api/v2/users/{user_id}/permissions-context": "USERS_READ",
    "GET /api/v2/users/new/form-context": "USERS_CREATE",
    "GET /api/v2/users/1/form-context (own user)": "USERS_EDIT_SELF",
    "POST /api/v2/download-links for /api/v2/batteries/1/grocycode": "MASTER_DATA_EDIT + STOCK",
    "POST /api/v2/download-links for /api/v2/chores/1/grocycode": "MASTER_DATA_EDIT + STOCK",
    "POST /api/v2/download-links for /api/v2/recipes/1/grocycode": "MASTER_DATA_EDIT + RECIPES",
    "POST /api/v2/download-links for /api/v2/stock/entries/1/grocycode": "MASTER_DATA_EDIT + STOCK",
    "POST /api/v2/download-links for /api/files/userfiles/bWFudWFsLnR4dA==": "MASTER_DATA_EDIT",
    "POST /api/v2/download-links for /api/calendar/ical": "MASTER_DATA_EDIT",
    "POST /api/v2/logout": "login",
}

# Values for the requests that must pass validation to reach every check.
_PATH_VALUES = {"entity": "products", "group": "userfiles", "file_name:path": "permissions.txt"}
_REQUESTS = {
    "POST /api/v2/shopping-lists/items": {"json": {"product_id": 1}},
    "POST /api/v2/meal-plan/{entry_id}/shopping-list": {"json": {}},
    "GET /api/v2/meal-plan/nutrition": {"params": {"start": "2026-01-01", "end": "2026-01-02"}},
    "POST /api/v2/download-links": {"json": {"path": "/api/v2/products/1/grocycode"}},
    "POST /api/v2/recipes/{recipe_id}/add-not-fulfilled-products-to-shoppinglist": {"json": {}},
}
# Requests whose permission depends on the path or the body.
_VARIANTS = {
    "GET /api/v2/users/new/form-context": ("GET", "/api/v2/users/new/form-context", {}),
    "GET /api/v2/users/1/form-context (own user)": ("GET", "/api/v2/users/1/form-context", {}),
    **{
        f"POST /api/v2/download-links for {target}": (
            "POST",
            "/api/v2/download-links",
            {"json": {"path": target}},
        )
        for target in (
            "/api/v2/batteries/1/grocycode",
            "/api/v2/chores/1/grocycode",
            "/api/v2/recipes/1/grocycode",
            "/api/v2/stock/entries/1/grocycode",
            "/api/files/userfiles/bWFudWFsLnR4dA==",
            "/api/calendar/ical",
        )
    },
}


def _requests(app, entry_id: int) -> list[tuple[str, str, str, dict]]:
    def value(match: re.Match[str]) -> str:
        name = match.group(1)
        return str(entry_id) if name == "entry_id" else _PATH_VALUES.get(name, "999999")

    routes = sorted(
        (route.path, method)
        for route in iter_route_contexts(app.router.routes)
        if route.path and route.path.startswith("/api/v2/") and route.methods
        for method in route.methods
    )
    requests = [
        (
            f"{method} {template}",
            method,
            re.sub(r"\{([^}]+)\}", value, template),
            _REQUESTS.get(f"{method} {template}", {}),
        )
        for template, method in routes
    ]
    requests += [(key, *request) for key, request in _VARIANTS.items()]
    # Logging out ends the administrator's key, so it comes last.
    return sorted(requests, key=lambda request: request[0] == "POST /api/v2/logout")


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


def test_every_v2_route_states_its_permission(client, api_headers, recorded):
    meal = client.post(
        "/api/objects/meal_plan",
        headers=api_headers,
        json={"day": "2026-01-01", "type": "note", "note": "Permissions"},
    )
    assert meal.status_code == 200, meal.text
    actual = {}
    for key, method, path, sample in _requests(client.app, meal.json()["created_object_id"]):
        if client.request(method, path, **sample).status_code != 401:
            actual[key] = "public"
            continue
        recorded.clear()
        client.request(method, path, headers=api_headers, **sample)
        actual[key] = " + ".join(recorded) or "login"
    assert actual == EXPECTED
