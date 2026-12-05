from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

RECIPES, RECIPES_MEALPLAN, STOCK = 9, 23, 7


def _ids(client: TestClient, headers: dict[str, str], entity: str) -> dict[str, int]:
    rows = client.get(f"/api/objects/{entity}", headers=headers).json()
    return {row["name"]: row["id"] for row in rows}


@pytest.fixture
def kitchen(client: TestClient, api_headers: dict[str, str]) -> dict[str, int]:
    """Seed names to ids: Greek Yogurt (piece), Rolled Oats (g), Whole Milk (ml)."""
    return {
        **_ids(client, api_headers, "products"),
        **{f"unit:{k}": v for k, v in _ids(client, api_headers, "quantity_units").items()},
        **{f"recipe:{k}": v for k, v in _ids(client, api_headers, "recipes").items()},
    }


def _nutrition(
    client: TestClient, headers: dict[str, str], product_id: int, unit: str, **nutrients: str
) -> None:
    response = client.put(
        f"/api/v2/products/{product_id}/nutrition",
        headers=headers,
        json={
            "basis": {"quantity": "100" if unit != "serving" else "1", "unit": unit},
            "nutrients": nutrients,
            "source": {"type": "manual"},
        },
    )
    assert response.status_code == 200, response.text


def _by_product(result: dict) -> dict[int, dict]:
    return {row["product_id"]: row for row in result["ingredients"]}


def test_recipe_totals_sum_nutrition_and_report_missing_data(
    client: TestClient, api_headers: dict[str, str], kitchen: dict[str, int]
) -> None:
    oats, milk, yogurt = kitchen["Rolled Oats"], kitchen["Whole Milk"], kitchen["Greek Yogurt"]
    _nutrition(client, api_headers, oats, "g", energy_kcal="370", protein_g="13", fiber_g="10")
    _nutrition(client, api_headers, milk, "ml", energy_kcal="64", protein_g="3.4")
    recipe = kitchen["recipe:Yogurt Bowl"]

    response = client.get(f"/api/v2/recipes/{recipe}/nutrition", headers=api_headers)
    assert response.status_code == 200, response.text
    result = response.json()
    rows = _by_product(result)
    # 50 g of oats at 370 kcal per 100 g, and the milk amount at 64 kcal per 100 ml.
    assert Decimal(rows[oats]["nutrients"]["energy_kcal"]) == Decimal("185")
    assert Decimal(rows[oats]["converted_amount"]) == Decimal("50")
    assert rows[oats]["status"] == "ok"
    milk_kcal = Decimal(rows[milk]["nutrients"]["energy_kcal"])
    assert milk_kcal == Decimal(rows[milk]["converted_amount"]) * Decimal("0.64")
    assert Decimal(result["totals"]["energy_kcal"]) == Decimal("185") + milk_kcal
    # The yogurt has no record: it is reported, and not counted as zero.
    assert rows[yogurt]["status"] == "no_nutrition"
    assert rows[yogurt]["nutrients"] == {}
    assert result["complete"] is False
    assert result["missing_nutrition_product_ids"] == [yogurt]
    assert result["missing_conversion_product_ids"] == []
    # Only the oats have fibre data, and the result says who lacks it.
    assert Decimal(result["totals"]["fiber_g"]) == Decimal("5")
    assert result["incomplete_nutrients"]["fiber_g"] == [milk]
    assert result["totals"]["salt_g"] is None
    assert Decimal(result["servings"]) == Decimal("1")
    assert Decimal(result["per_serving"]["energy_kcal"]) == Decimal(result["totals"]["energy_kcal"])


def test_recipe_totals_scale_with_servings_and_use_unit_conversion(
    client: TestClient, api_headers: dict[str, str], kitchen: dict[str, int]
) -> None:
    oats = kitchen["Rolled Oats"]
    _nutrition(client, api_headers, oats, "g", energy_kcal="370")
    recipe = kitchen["recipe:Yogurt Bowl"]
    base = client.get(f"/api/v2/recipes/{recipe}/nutrition", headers=api_headers).json()
    doubled = client.get(
        f"/api/v2/recipes/{recipe}/nutrition?servings=2", headers=api_headers
    ).json()
    assert Decimal(doubled["servings"]) == Decimal("2")
    assert Decimal(doubled["totals"]["energy_kcal"]) == 2 * Decimal(base["totals"]["energy_kcal"])
    assert Decimal(doubled["per_serving"]["energy_kcal"]) == Decimal(
        base["per_serving"]["energy_kcal"]
    )

    # Kilograms convert to the gram basis through the quantity-unit conversion.
    created = client.post(
        "/api/objects/recipes", headers=api_headers, json={"name": "Porridge", "base_servings": 1}
    )
    porridge = int(created.json()["created_object_id"])
    position = client.post(
        "/api/objects/recipes_pos",
        headers=api_headers,
        json={
            "recipe_id": porridge,
            "product_id": oats,
            "amount": 0.2,
            "qu_id": kitchen["unit:Kilogram"],
        },
    )
    assert position.status_code == 200, position.text
    result = client.get(f"/api/v2/recipes/{porridge}/nutrition", headers=api_headers).json()
    row = _by_product(result)[oats]
    assert Decimal(row["converted_amount"]) == Decimal("200")
    assert Decimal(result["totals"]["energy_kcal"]) == Decimal("740")
    assert result["complete"] is True


def test_serving_basis_reads_one_stock_unit_as_one_serving(
    client: TestClient, api_headers: dict[str, str], kitchen: dict[str, int]
) -> None:
    yogurt = kitchen["Greek Yogurt"]
    _nutrition(client, api_headers, yogurt, "serving", energy_kcal="97")
    recipe = kitchen["recipe:Yogurt Bowl"]
    result = client.get(f"/api/v2/recipes/{recipe}/nutrition", headers=api_headers).json()
    row = _by_product(result)[yogurt]
    assert row["basis_unit"] == "serving"
    assert Decimal(row["nutrients"]["energy_kcal"]) == Decimal("97")


def test_nested_recipes_are_included_and_scaled(
    client: TestClient, api_headers: dict[str, str], kitchen: dict[str, int]
) -> None:
    oats = kitchen["Rolled Oats"]
    _nutrition(client, api_headers, oats, "g", energy_kcal="370")
    inner = kitchen["recipe:Yogurt Bowl"]
    created = client.post("/api/objects/recipes", headers=api_headers, json={"name": "Breakfast"})
    outer = int(created.json()["created_object_id"])
    nested = client.post(
        "/api/objects/recipes_nestings",
        headers=api_headers,
        json={"recipe_id": outer, "includes_recipe_id": inner, "servings": 2},
    )
    assert nested.status_code == 200, nested.text
    result = client.get(f"/api/v2/recipes/{outer}/nutrition", headers=api_headers).json()
    row = _by_product(result)[oats]
    assert Decimal(row["amount"]) == Decimal("100")
    assert Decimal(row["nutrients"]["energy_kcal"]) == Decimal("370")


def test_recipe_totals_errors_and_permissions(
    client: TestClient, api_headers: dict[str, str], kitchen: dict[str, int], user_headers
) -> None:
    recipe = kitchen["recipe:Yogurt Bowl"]
    assert client.get("/api/v2/recipes/999/nutrition", headers=api_headers).status_code == 404
    bad = client.get(f"/api/v2/recipes/{recipe}/nutrition?servings=0", headers=api_headers)
    assert bad.status_code == 422
    stock_only = user_headers([STOCK])
    denied = client.get(f"/api/v2/recipes/{recipe}/nutrition", headers=stock_only)
    assert denied.status_code == 403
    allowed = client.get(f"/api/v2/recipes/{recipe}/nutrition", headers=user_headers([RECIPES]))
    assert allowed.status_code == 403  # Nutrition reads also need the stock permission.
    both = client.get(f"/api/v2/recipes/{recipe}/nutrition", headers=user_headers([RECIPES, STOCK]))
    assert both.status_code == 200
    assert client.get(f"/api/v2/recipes/{recipe}/nutrition").status_code == 401


def test_meal_plan_totals_cover_recipes_products_and_notes(
    client: TestClient, api_headers: dict[str, str], kitchen: dict[str, int]
) -> None:
    oats, milk = kitchen["Rolled Oats"], kitchen["Whole Milk"]
    yogurt = kitchen["Greek Yogurt"]
    _nutrition(client, api_headers, oats, "g", energy_kcal="370")
    _nutrition(client, api_headers, milk, "ml", energy_kcal="64")
    # The yogurt is stocked in pieces and has no piece to gram conversion.
    _nutrition(client, api_headers, yogurt, "g", energy_kcal="60")
    recipe = kitchen["recipe:Yogurt Bowl"]
    today = date.today()
    day_two = today + timedelta(days=1)
    entries = [
        {"day": today.isoformat(), "type": "recipe", "recipe_id": recipe, "recipe_servings": 2},
        {
            "day": today.isoformat(),
            "type": "product",
            "product_id": oats,
            "product_amount": 100,
            "product_qu_id": kitchen["unit:Gram"],
        },
        {
            "day": day_two.isoformat(),
            "type": "product",
            "product_id": yogurt,
            "product_amount": 1,
            "product_qu_id": kitchen["unit:Piece"],
        },
        {"day": day_two.isoformat(), "type": "note", "note": "Eat out"},
    ]
    for entry in entries:
        created = client.post("/api/objects/meal_plan", headers=api_headers, json=entry)
        assert created.status_code == 200, created.text

    response = client.get(
        f"/api/v2/meal-plan/nutrition?start={today}&end={day_two}", headers=api_headers
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert [len(day["entry_ids"]) for day in result["days"]] == [2, 2]
    first, second = result["days"]
    recipe_meal, product_meal, yogurt_meal, note = result["entries"]
    assert recipe_meal["counted"] and recipe_meal["label"] == "Yogurt Bowl"
    assert recipe_meal["nutrition"]["ingredients"]
    assert Decimal(product_meal["nutrition"]["totals"]["energy_kcal"]) == Decimal("370")
    # The yogurt entry has no conversion and is flagged; it adds nothing to the total.
    assert yogurt_meal["complete"] is False
    assert yogurt_meal["nutrition"]["missing_conversion_product_ids"] == [yogurt]
    assert yogurt_meal["nutrition"]["ingredients"][0]["status"] == "no_conversion"
    assert yogurt_meal["nutrition"]["totals"]["energy_kcal"] is None
    assert note["counted"] is False and note["complete"] is True
    assert first["complete"] is False  # The recipe has the same yogurt with no conversion.
    assert second["complete"] is False
    assert second["totals"]["energy_kcal"] is None
    recipe_kcal = Decimal(recipe_meal["nutrition"]["totals"]["energy_kcal"])
    assert Decimal(first["totals"]["energy_kcal"]) == recipe_kcal + Decimal("370")
    assert Decimal(result["totals"]["energy_kcal"]) == Decimal(first["totals"]["energy_kcal"])
    assert result["complete"] is False

    only_first = client.get(
        f"/api/v2/meal-plan/nutrition?start={today}&end={today}", headers=api_headers
    ).json()
    assert len(only_first["entries"]) == 2


def test_meal_plan_totals_validate_range_and_permissions(
    client: TestClient, api_headers: dict[str, str], user_headers
) -> None:
    url = "/api/v2/meal-plan/nutrition"
    empty = client.get(f"{url}?start=2030-01-01&end=2030-01-07", headers=api_headers)
    assert empty.status_code == 200
    assert empty.json()["entries"] == [] and empty.json()["complete"] is True
    assert (
        client.get(f"{url}?start=2030-01-07&end=2030-01-01", headers=api_headers).status_code == 422
    )
    assert (
        client.get(f"{url}?start=2030-01-01&end=2032-01-01", headers=api_headers).status_code == 422
    )
    assert client.get(f"{url}?start=2030-01-01", headers=api_headers).status_code == 422
    window = "?start=2030-01-01&end=2030-01-07"
    assert client.get(url + window, headers=user_headers([STOCK])).status_code == 403
    allowed = user_headers([RECIPES_MEALPLAN, STOCK])
    assert client.get(url + window, headers=allowed).status_code == 200


def _record(
    client: TestClient,
    headers: dict[str, str],
    product_id: int,
    nutrients: dict[str, str],
    allergens: dict[str, str] | None,
    unit: str = "g",
) -> None:
    body: dict = {
        "basis": {"quantity": "100", "unit": unit},
        "nutrients": nutrients,
        "source": {"type": "manual"},
    }
    if allergens is not None:
        body["allergens"] = allergens
    response = client.put(f"/api/v2/products/{product_id}/nutrition", headers=headers, json=body)
    assert response.status_code == 200, response.text


def test_totals_sum_micronutrients_and_union_allergens(
    client: TestClient, api_headers: dict[str, str], kitchen: dict[str, int]
) -> None:
    oats, milk, yogurt = kitchen["Rolled Oats"], kitchen["Whole Milk"], kitchen["Greek Yogurt"]
    _record(
        client,
        api_headers,
        oats,
        {"energy_kcal": "370", "iron_mg": "4.0"},
        {"gluten": "contains", "milk": "may_contain", "eggs": "free", "fish": "free"},
    )
    _record(
        client,
        api_headers,
        milk,
        {"energy_kcal": "64", "calcium_mg": "120"},
        {"milk": "contains", "eggs": "free"},
        unit="ml",
    )
    recipe = kitchen["recipe:Yogurt Bowl"]
    result = client.get(f"/api/v2/recipes/{recipe}/nutrition", headers=api_headers).json()
    rows = _by_product(result)
    # 50 g of oats at 4 mg of iron per 100 g.
    assert Decimal(result["totals"]["iron_mg"]) == Decimal("2")
    assert Decimal(rows[milk]["nutrients"]["calcium_mg"]) > 0
    assert result["totals"]["zinc_mg"] is None
    assert result["incomplete_nutrients"]["iron_mg"] == [milk]
    assert "zinc_mg" not in result["incomplete_nutrients"]
    # `contains` wins over `may_contain`; `free` needs every ingredient to say so.
    assert result["allergens"] == {"gluten": "contains", "milk": "contains"}
    assert yogurt in result["unknown_allergen_product_ids"]
    assert milk not in result["unknown_allergen_product_ids"]
    assert yogurt in result["incomplete_allergens"]["eggs"]
    assert "milk" not in result["incomplete_allergens"]

    _record(client, api_headers, yogurt, {"energy_kcal": "60"}, {"eggs": "free"})
    _record(client, api_headers, oats, {"energy_kcal": "370"}, None)
    again = client.get(f"/api/v2/recipes/{recipe}/nutrition", headers=api_headers).json()
    assert again["allergens"] == {"milk": "contains"}
    assert again["unknown_allergen_product_ids"] == [oats]
    assert again["incomplete_allergens"]["eggs"] == [oats]

    today = date.today().isoformat()
    added = client.post(
        "/api/objects/meal_plan",
        headers=api_headers,
        json={"day": today, "type": "recipe", "recipe_id": recipe, "recipe_servings": 1},
    )
    assert added.status_code < 300, added.text
    plan = client.get(
        f"/api/v2/meal-plan/nutrition?start={today}&end={today}", headers=api_headers
    ).json()
    assert plan["allergens"] == {"milk": "contains"}
    assert plan["days"][0]["allergens"] == {"milk": "contains"}
    assert plan["unknown_allergen_product_ids"] == [oats]
