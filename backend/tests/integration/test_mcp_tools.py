from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient

RECIPES, MEALPLAN, STOCK = 9, 23, 7


class Tools:
    def __init__(self, client: TestClient, headers: dict[str, str]) -> None:
        self.client = client
        self.headers = headers

    def raw(self, tool: str, **arguments: Any):
        return self.client.post(
            "/api/v2/mcp/call",
            headers=self.headers,
            json={"tool": tool, "arguments": arguments},
        )

    def __call__(self, tool: str, **arguments: Any) -> Any:
        response = self.raw(tool, **arguments)
        assert response.status_code == 200, response.text
        return response.json()


@pytest.fixture
def call(client: TestClient, api_headers: dict[str, str]) -> Tools:
    return Tools(client, api_headers)


def _stock(call: Tools, product_id: int = 1) -> float:
    return call("products_get", product_id=product_id)["stock_amount"]


def test_search_tools_find_records_by_name(call: Tools) -> None:
    assert [row["name"] for row in call("products_search", query="Yogurt")] == ["Greek Yogurt"]
    assert [row["name"] for row in call("recipes_search", query="Yogurt")] == ["Yogurt Bowl"]


def test_inventory_transfer_open_set_amount_and_undo(call: Tools) -> None:
    call("inventory_purchase", product_id=1, amount=4, location_id=1)

    moved = call("inventory_transfer", product_id=1, amount=1, location_id_from=1, location_id_to=2)
    assert moved
    stock = call("inventory_list", product_id=1)
    assert {row["location_id"] for row in stock} == {1, 2}

    opened = call("inventory_open", product_id=1, amount=1)
    assert opened
    assert sum(row["amount"] for row in call("inventory_list", product_id=1) if row["open"]) == 1

    corrected = call("inventory_set_amount", product_id=1, new_amount=7, note="recount")
    assert corrected
    assert _stock(call) == 7

    booking = corrected[0]
    assert call("stock_undo", booking_id=booking["id"])["undone"] is True
    assert _stock(call) == 4
    assert call.raw("stock_undo", booking_id=booking["id"]).status_code == 400

    purchased = call("inventory_purchase", product_id=1, amount=2)
    undone = call("stock_undo", transaction_id=purchased[0]["transaction_id"])
    assert undone["undone"] is True
    assert _stock(call) == 4


def test_stock_undo_needs_exactly_one_id(call: Tools) -> None:
    assert call.raw("stock_undo").status_code == 422
    both = call.raw("stock_undo", booking_id=1, transaction_id="x")
    assert both.status_code == 422


def test_inventory_tools_report_domain_errors(call: Tools) -> None:
    same = call.raw(
        "inventory_transfer", product_id=1, amount=1, location_id_from=1, location_id_to=1
    )
    assert same.status_code == 400
    assert call.raw("inventory_open", product_id=1, amount=1).status_code == 400
    assert call.raw("inventory_set_amount", product_id=1, new_amount=-1).status_code == 400
    bad_date = call.raw("inventory_set_amount", product_id=1, new_amount=1, best_before_date="soon")
    assert bad_date.status_code == 422


def test_chores_tasks_and_batteries(
    call: Tools, client: TestClient, api_headers: dict[str, str]
) -> None:
    chore = client.post(
        "/api/objects/chores",
        headers=api_headers,
        json={"name": "Vacuum", "period_type": "manually"},
    )
    chore_id = int(chore.json()["created_object_id"])
    assert "Vacuum" in [row["chore_name"] for row in call("chores_list")]
    execution = call("chore_execute", chore_id=chore_id)
    assert execution["chore_id"] == chore_id
    assert execution["done_by_user_id"] == 1
    assert call.raw("chore_execute", chore_id=999).status_code == 400

    task = client.post("/api/objects/tasks", headers=api_headers, json={"name": "Pay bills"})
    task_id = int(task.json()["created_object_id"])
    assert "Pay bills" in [row["name"] for row in call("tasks_list")]
    done = call("task_complete", task_id=task_id, done_time="2030-01-02 03:04:05")
    assert done == {"task_id": task_id, "done": True, "done_time": "2030-01-02 03:04:05"}
    stored = client.get(f"/api/objects/tasks/{task_id}", headers=api_headers).json()
    assert stored["done"] == 1
    assert call.raw("task_complete", task_id=999).status_code == 400

    battery = client.post("/api/objects/batteries", headers=api_headers, json={"name": "Remote"})
    battery_id = int(battery.json()["created_object_id"])
    assert "Remote" in [row["battery"]["name"] for row in call("batteries_list")]
    charged = call("battery_charge", battery_id=battery_id)
    assert charged["battery_id"] == battery_id
    assert call.raw("battery_charge", battery_id=999).status_code == 400


def test_meal_plan_add_get_consume_and_fulfillment(call: Tools) -> None:
    today = date.today()
    entry = call("meal_plan_add", day=today.isoformat(), recipe_id=1, recipe_servings=2)
    assert entry["type"] == "recipe" and entry["recipe_servings"] == 2
    note = call(
        "meal_plan_add", day=(today + timedelta(days=3)).isoformat(), type="note", note="Out"
    )
    window = call(
        "meal_plan_get", start=today.isoformat(), end=(today + timedelta(days=1)).isoformat()
    )
    assert [row["id"] for row in window] == [entry["id"]]
    wider = call(
        "meal_plan_get", start=today.isoformat(), end=(today + timedelta(days=5)).isoformat()
    )
    assert [row["id"] for row in wider] == [entry["id"], note["id"]]
    assert call.raw("meal_plan_get", start="2030-02-01", end="2030-01-01").status_code == 422
    assert call.raw("meal_plan_add", day="tomorrow").status_code == 422

    short = call("recipe_fulfillment", recipe_id=1)
    assert short["need_fulfilled"] is False
    for product_id, amount in ((1, 1), (2, 50), (3, 100)):
        call("inventory_purchase", product_id=product_id, amount=amount)
    assert call("recipe_fulfillment", recipe_id=1, servings=1)["need_fulfilled"] is True
    consumed = call("recipe_consume", recipe_id=1)
    assert consumed["recipe_id"] == 1
    assert len(consumed["bookings"]) == 3
    assert _stock(call, 2) == 0
    assert call.raw("recipe_consume", recipe_id=999).status_code == 404


def test_nutrition_proposal_listing_and_rejection(call: Tools) -> None:
    proposal = call(
        "nutrition_propose_update",
        payload={
            "product_id": 1,
            "basis": {"quantity": "100", "unit": "g"},
            "nutrients": {"energy_kcal": "50"},
        },
    )
    pending = call("nutrition_proposals_list")
    assert [row["id"] for row in pending] == [proposal["id"]]
    assert call("nutrition_proposals_list", product_id=2) == []
    rejected = call("nutrition_proposal_reject", proposal_id=proposal["id"], reason="blurry photo")
    assert rejected["status"] == "rejected"
    assert call("nutrition_proposals_list") == []
    everything = call("nutrition_proposals_list", status=None)
    assert [row["conflict_reason"] for row in everything] == ["blurry photo"]
    assert call.raw("nutrition_proposal_reject", proposal_id=proposal["id"]).status_code == 400
    assert call.raw("nutrition_proposals_list", status="nonsense").status_code == 422


def test_nutrition_totals_tools_match_the_http_routes(
    call: Tools, client: TestClient, api_headers: dict[str, str]
) -> None:
    call(
        "nutrition_upsert",
        product_id=2,
        payload={"basis": {"quantity": "100", "unit": "g"}, "nutrients": {"energy_kcal": "370"}},
    )
    totals = call("recipe_nutrition_totals", recipe_id=1)
    assert totals == client.get("/api/v2/recipes/1/nutrition", headers=api_headers).json()
    assert totals["missing_nutrition_product_ids"] == [1, 3]
    doubled = call("recipe_nutrition_totals", recipe_id=1, servings=2)
    assert Decimal(doubled["servings"]) == 2
    assert Decimal(doubled["totals"]["energy_kcal"]) == 2 * Decimal(totals["totals"]["energy_kcal"])
    today = date.today().isoformat()
    call("meal_plan_add", day=today, recipe_id=1)
    plan = call("meal_plan_nutrition_totals", start=today, end=today)
    http = client.get(f"/api/v2/meal-plan/nutrition?start={today}&end={today}", headers=api_headers)
    assert plan == http.json()
    assert plan["complete"] is False
    assert call.raw("meal_plan_nutrition_totals", start=today, end="2000-01-01").status_code == 422


def test_shopping_lists_and_documented_default_list(call: Tools) -> None:
    lists = call("shopping_lists_list")
    assert lists[0]["id"] == 1
    assert {"id", "name", "item_count"} <= set(lists[0])
    call("shopping_list_add", product_id=1, amount=2)
    assert [item["product_id"] for item in call("shopping_list_get")["items"]] == [1]
    assert call("shopping_list_get", shopping_list_id=lists[0]["id"])["id"] == 1
    assert call.raw("shopping_list_get", shopping_list_id=999).status_code == 404


DENIED_CALLS: dict[str, dict[str, Any]] = {
    "inventory_transfer": {
        "product_id": 1,
        "amount": 1,
        "location_id_from": 1,
        "location_id_to": 2,
    },
    "inventory_open": {"product_id": 1},
    "inventory_set_amount": {"product_id": 1, "new_amount": 1},
    "stock_undo": {"booking_id": 1},
    "chores_list": {},
    "chore_execute": {"chore_id": 1},
    "tasks_list": {},
    "task_complete": {"task_id": 1},
    "batteries_list": {},
    "battery_charge": {"battery_id": 1},
    "meal_plan_get": {"start": "2030-01-01", "end": "2030-01-02"},
    "meal_plan_add": {"day": "2030-01-01", "type": "note", "note": "x"},
    "recipe_consume": {"recipe_id": 1},
    "recipe_fulfillment": {"recipe_id": 1},
    "recipe_nutrition_totals": {"recipe_id": 1},
    "meal_plan_nutrition_totals": {"start": "2030-01-01", "end": "2030-01-02"},
    "nutrition_proposals_list": {},
    "nutrition_proposal_reject": {"proposal_id": 1},
    "shopping_lists_list": {},
}


@pytest.mark.parametrize("tool", sorted(DENIED_CALLS))
def test_new_tools_deny_a_user_without_the_permission(
    client: TestClient, user_headers, tool: str
) -> None:
    headers = user_headers([])
    response = Tools(client, headers).raw(tool, **DENIED_CALLS[tool])
    assert response.status_code == 403, response.text
    assert response.json()["error_code"] == "forbidden"


@pytest.mark.parametrize(
    ("tool", "arguments", "permission"),
    [
        ("recipe_nutrition_totals", {"recipe_id": 1}, RECIPES),
        ("meal_plan_nutrition_totals", {"start": "2030-01-01", "end": "2030-01-02"}, MEALPLAN),
    ],
)
def test_nutrition_totals_tools_need_stock_like_the_http_routes(
    client: TestClient, user_headers, tool: str, arguments: dict[str, Any], permission: int
) -> None:
    without_stock = Tools(client, user_headers([permission])).raw(tool, **arguments)
    assert without_stock.status_code == 403, without_stock.text
    assert (
        Tools(client, user_headers([permission, STOCK])).raw(tool, **arguments).status_code == 200
    )


def test_new_tools_run_as_the_calling_users_granted_permissions(
    client: TestClient, user_headers
) -> None:
    # Permission ids: RECIPES_MEALPLAN 23, STOCK_TRANSFER 18, CHORE_TRACK_EXECUTION 24.
    limited = Tools(client, user_headers([23, 18]))
    assert limited("meal_plan_get", start="2030-01-01", end="2030-01-02") == []
    assert limited.raw("chore_execute", chore_id=1).status_code == 403
    assert limited.raw("stock_undo", booking_id=1).status_code == 403
    granted = Tools(client, user_headers([24]))
    assert granted("chore_execute", chore_id=1)["done_by_user_id"] > 1


def test_nutrition_tools_accept_and_return_micronutrients_and_allergens(call: Tools) -> None:
    payload = {
        "basis": {"quantity": "100", "unit": "g"},
        "nutrients": {"energy_kcal": "50", "vitamin_c_mg": "12", "selenium_ug": "5"},
        "allergens": {"sesame": "contains", "lupin": "may_contain"},
    }
    proposal = call("nutrition_propose_update", payload={"product_id": 1, **payload})
    assert proposal["payload"]["allergens"] == payload["allergens"]
    committed = call("nutrition_commit_update", proposal_id=proposal["id"])
    assert Decimal(committed["nutrients"]["vitamin_c_mg"]) == 12
    assert committed["allergens"] == payload["allergens"]
    assert call("nutrition_get", product_id=1)["allergens"] == payload["allergens"]
    written = call(
        "nutrition_upsert", product_id=2, payload={**payload, "allergens": {"fish": "free"}}
    )
    assert written["allergens"] == {"fish": "free"}
    bad = call.raw("nutrition_upsert", product_id=2, payload={**payload, "allergens": {"x": "y"}})
    assert bad.status_code == 422


def test_shopping_list_add_needs_the_list_permission_like_the_http_route(
    client: TestClient, user_headers
) -> None:
    only_add = Tools(client, user_headers([21])).raw("shopping_list_add", product_id=1, amount=1)
    assert only_add.status_code == 403, only_add.text
    allowed = Tools(client, user_headers([8])).raw("shopping_list_add", product_id=1, amount=1)
    assert allowed.status_code == 200, allowed.text
