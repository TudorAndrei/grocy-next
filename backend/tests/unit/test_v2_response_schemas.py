"""A v2 JSON route must describe its answer, because the web client generates types from it."""

from typing import Any

import pytest

from grocy.main import create_app

# Routes whose answer is a typed object (or a list of typed objects).
TYPED_ROUTES = [
    ("get", "/api/v2/access/api-keys-context"),
    ("get", "/api/v2/access/api-keys/new"),
    ("get", "/api/v2/api-keys"),
    ("post", "/api/v2/api-keys"),
    ("get", "/api/v2/batteries/journal"),
    ("get", "/api/v2/batteries/overview"),
    ("get", "/api/v2/calendar/context"),
    ("get", "/api/v2/calendar/events"),
    ("get", "/api/v2/chores/journal"),
    ("get", "/api/v2/chores/overview"),
    ("get", "/api/v2/chores/tracking/users"),
    ("get", "/api/v2/chores/{chore_id}/card"),
    ("get", "/api/v2/chores/{chore_id}/editor"),
    ("get", "/api/v2/content/{entity}/{object_id}"),
    ("get", "/api/v2/custom-data/catalog"),
    ("get", "/api/v2/custom-data/fields"),
    ("get", "/api/v2/custom-data/userobjects/{name}"),
    ("get", "/api/v2/localization"),
    ("get", "/api/v2/mcp/tools"),
    ("get", "/api/v2/meal-plan/calendar"),
    ("post", "/api/v2/meal-plan/{entry_id}/consume"),
    ("post", "/api/v2/meal-plan/{entry_id}/shopping-list"),
    ("get", "/api/v2/mealplan-sections"),
    ("get", "/api/v2/mealplan-sections/editor"),
    ("get", "/api/v2/products/context"),
    ("get", "/api/v2/products/native-editor"),
    ("get", "/api/v2/recipes/editor"),
    ("get", "/api/v2/recipes/ingredient-editor"),
    ("get", "/api/v2/settings/shopping-context"),
    ("get", "/api/v2/settings/stock-context"),
    ("get", "/api/v2/setup"),
    ("post", "/api/v2/setup"),
    ("post", "/api/v2/login"),
    ("get", "/api/v2/shopping-lists"),
    ("get", "/api/v2/shopping-lists/editor"),
    ("get", "/api/v2/shopping-lists/items/editor"),
    ("post", "/api/v2/shopping-lists/items"),
    ("get", "/api/v2/shopping-lists/native-context"),
    ("get", "/api/v2/shopping-lists/{shopping_list_id}"),
    ("post", "/api/v2/shopping-lists/{shopping_list_id}/items/{item_id}/purchase"),
    ("get", "/api/v2/stock/consume/editor"),
    ("get", "/api/v2/stock/entries/native-editor"),
    ("get", "/api/v2/stock/entries/{entry_id}/editor"),
    ("get", "/api/v2/stock/inventory/editor"),
    ("get", "/api/v2/stock/overview"),
    ("get", "/api/v2/stock/purchase/editor"),
    ("get", "/api/v2/stock/transfer/editor"),
    ("get", "/api/v2/system/about"),
    ("get", "/api/v2/system/login-context"),
    ("get", "/api/v2/tasks/form-context"),
    ("get", "/api/v2/tasks/overview"),
    ("get", "/api/v2/users/overview"),
    ("get", "/api/v2/users/{user_id}/form-context"),
    ("get", "/api/v2/users/{user_id}/permissions-context"),
]


@pytest.fixture(scope="module")
def document() -> dict[str, Any]:
    return create_app().openapi()


def _resolve(document: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
    while "$ref" in schema:
        node: Any = document
        for part in schema["$ref"].removeprefix("#/").split("/"):
            node = node[part]
        schema = node
    return schema


@pytest.mark.parametrize(("method", "path"), TYPED_ROUTES)
def test_route_describes_its_json_answer(document: dict[str, Any], method: str, path: str) -> None:
    responses = document["paths"][path][method]["responses"]
    success = next(code for code in ("200", "201") if code in responses)
    schema = _resolve(document, responses[success]["content"]["application/json"]["schema"])
    if schema.get("type") == "array":
        schema = _resolve(document, schema["items"])
    assert schema.get("type") == "object"
    assert schema.get("properties")
