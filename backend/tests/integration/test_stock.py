from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from grocy.db.session import get_session_factory


def test_purchase_and_consume(client: TestClient, api_headers: dict[str, str]) -> None:
    products = client.get("/api/objects/products", headers=api_headers).json()
    product_id = products[0]["id"]

    purchased = client.post(
        f"/api/stock/products/{product_id}/add",
        headers=api_headers,
        json={"amount": 3},
    )
    assert purchased.status_code == 200

    details = client.get(f"/api/stock/products/{product_id}", headers=api_headers)
    assert details.status_code == 200
    assert details.json()["stock_amount"] == 3

    consumed = client.post(
        f"/api/stock/products/{product_id}/consume",
        headers=api_headers,
        json={"amount": 1},
    )
    assert consumed.status_code == 200

    details = client.get(f"/api/stock/products/{product_id}", headers=api_headers)
    assert details.json()["stock_amount"] == 2


def test_bookings_without_dates_use_the_server_day(client, api_headers, server_clock):
    server_clock(datetime(2031, 5, 4, 23, 30))
    product_id = client.get("/api/objects/products", headers=api_headers).json()[0]["id"]
    client.put(
        f"/api/objects/products/{product_id}",
        headers=api_headers,
        json={"default_best_before_days": 3, "default_best_before_days_after_open": 1},
    )
    booked = client.post(
        f"/api/stock/products/{product_id}/add", headers=api_headers, json={"amount": 1}
    )
    assert booked.status_code == 200, booked.text
    opened = client.post(
        f"/api/stock/products/{product_id}/open", headers=api_headers, json={"amount": 1}
    )
    assert opened.status_code == 200, opened.text
    entry = client.get(f"/api/stock/products/{product_id}/entries", headers=api_headers).json()[0]
    assert (entry["purchased_date"], entry["opened_date"], entry["best_before_date"]) == (
        "2031-05-04",
        "2031-05-04",
        "2031-05-05",
    )


def test_product_details_keep_native_numeric_types_and_saved_price_precision(client, api_headers):
    base = "/api/stock/products/1"
    created = client.post(
        "/api/objects/shopping_locations",
        headers=api_headers,
        json={"name": "History shop", "active": 0},
    )
    created.raise_for_status()
    store = int(created.json()["created_object_id"])
    bookings = []
    for price in (1.5, 1.5, 2.5):
        response = client.post(
            f"{base}/add",
            headers=api_headers,
            json={"amount": 1, "price": price, "shopping_location_id": store},
        )
        assert response.status_code == 200, response.text
        bookings.append(response.json()[0]["id"])
    for amount, spoiled in ((1, False), (0.5, True)):
        response = client.post(
            f"{base}/consume",
            headers=api_headers,
            json={"amount": amount, "spoiled": spoiled, "exact_amount": True},
        )
        assert response.status_code == 200, response.text
    details = client.get(base, headers=api_headers).json()
    assert "qu_factor_purchase_to_stock" not in details["product"]
    assert details["qu_conversion_factor_purchase_to_stock"] == 1.0
    assert details["qu_conversion_factor_price_to_stock"] == 1.0
    assert {key: details[key] for key in ("avg_price", "spoil_rate_percent")} == {
        "avg_price": 1.8333333333333333,
        "spoil_rate_percent": 33.333333333333336,
    }

    async def retain_saved_prices():
        async with get_session_factory()() as session:
            await session.execute(
                text(
                    "UPDATE cache__products_average_price SET price=0.123456789123456 "
                    "WHERE product_id=1"
                )
            )
            await session.execute(
                text(
                    "UPDATE cache__products_last_purchased SET price=7.123456789123456 "
                    "WHERE product_id=1"
                )
            )
            await session.commit()

    assert client.portal is not None
    client.portal.call(retain_saved_prices)
    saved = client.get(base, headers=api_headers).json()
    assert saved["avg_price"] == 0.123456789123456
    assert saved["last_price"] == 7.123456789123456

    async def retain_history_precision():
        async with get_session_factory()() as session:
            await session.execute(
                text("UPDATE stock_log SET price=0.123456789123456 WHERE id=:id"),
                {"id": bookings[0]},
            )
            await session.commit()

    client.portal.call(retain_history_precision)
    history = client.get(f"{base}/price-history", headers=api_headers).json()
    assert any(row["price"] == 0.123456789123456 for row in history)
    assert all(row["shopping_location"]["active"] == 0 for row in history)


@pytest.mark.parametrize(("first_price", "average"), [(2, 3), (2.25, 3.8)])
def test_purchase_history_keeps_dates_weighted_prices_and_undo(
    client: TestClient, api_headers: dict, first_price: float, average: float
):
    base = "/api/stock/products/1"
    for body in (
        {
            "amount": 4,
            "price": first_price,
            "purchased_date": "2027-01-10",
            "best_before_date": "2027-02-06",
        },
        {
            "amount": 1,
            "price": 10,
            "purchased_date": "2027-01-01",
            "best_before_date": "2027-01-15",
        },
    ):
        result = client.post(f"{base}/add", headers=api_headers, json=body)
        assert result.status_code == 200
    details = client.get(base, headers=api_headers).json()
    assert details["last_purchased"] == "2027-01-10"
    assert details["last_price"] == first_price
    assert details["avg_price"] == average
    assert details["current_price"] == details["oldest_price"] == 10
    assert details["stock_value"] == 4 * first_price + 10
    assert details["average_shelf_life_days"] == 20.5
    history = client.get(f"{base}/price-history", headers=api_headers).json()
    assert [row["date"] for row in history] == ["2027-01-10", "2027-01-01"]
    average_row = client.get("/api/objects/products_average_price", headers=api_headers).json()[0]
    assert average_row["price"] == average
    assert (
        client.post(
            f"/api/stock/bookings/{result.json()[0]['id']}/undo", headers=api_headers
        ).status_code
        == 204
    )
    restored = client.get(base, headers=api_headers).json()
    assert restored["avg_price"] == restored["current_price"] == first_price
    assert restored["stock_value"] == 4 * first_price


@pytest.mark.parametrize(
    "opened,previous",
    [
        (False, None),
        (True, None),
        (True, "2020-01-02"),
        (True, "2020-01-02 00:00:00"),
        (True, "2020-01-02 12:34:56"),
        (False, "2020-01-02"),
    ],
)
def test_stock_entry_edit_undo_follows_correlated_booking_rules(
    client: TestClient, api_headers: dict, opened: bool, previous: str | None
):
    client.headers.update(api_headers)
    base = "/api/stock/products/1"
    assert (
        client.post(
            f"{base}/add",
            json={"amount": 4, "price": 2.5, "purchased_date": "2027-01-01", "note": "original"},
        ).status_code
        == 200
    )
    assert client.post(f"{base}/consume", json={"amount": 1}).status_code == 200
    entry = client.get(f"{base}/entries").json()[0]
    if previous is not None:

        async def import_opened_date():
            async with get_session_factory()() as session:
                await session.execute(
                    text("UPDATE stock SET opened_date=:opened,open=1 WHERE id=:id"),
                    {"opened": previous, "id": entry["id"]},
                )
                await session.commit()

        assert client.portal is not None
        client.portal.call(import_opened_date)
    edited = client.put(
        f"/api/stock/entry/{entry['id']}",
        json={
            "amount": 5,
            "open": opened,
            "price": 3.25,
            "purchased_date": "2027-01-04",
            "note": "corrected",
        },
    )
    assert edited.status_code == 200
    bookings = edited.json()
    assert [row["transaction_type"] for row in bookings] == ["stock-edit-old", "stock-edit-new"]
    assert [row["price"] for row in bookings] == [2.5, 3.25]
    expected_opened = (previous or date.today().isoformat()) if opened else None
    assert [row["opened_date"] for row in bookings] == [previous, expected_opened]
    assert client.get(f"/api/stock/entry/{entry['id']}").json()["opened_date"] == expected_opened
    assert (
        client.get(f"/api/stock/bookings/{bookings[1]['id']}").json()["opened_date"]
        == expected_opened
    )
    consumed = client.post(f"{base}/consume", json={"amount": 1})
    assert consumed.status_code == 200
    undone = client.post(f"/api/stock/bookings/{bookings[0]['id']}/undo")
    assert undone.status_code == 204
    restored = client.get(f"/api/stock/entry/{entry['id']}").json()
    assert (
        restored["amount"],
        restored["price"],
        restored["purchased_date"],
        restored["note"],
    ) == (3, 2.5, "2027-01-01", "original")
    assert restored["opened_date"] == previous
    assert client.get(base).json()["avg_price"] == 3.25
