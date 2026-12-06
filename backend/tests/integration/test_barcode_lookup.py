from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient


def _off_response(payload: dict, status_code: int = 200) -> httpx.Response:
    request = httpx.Request("GET", "https://world.openfoodfacts.org/api/v2/product/3017620422003")
    return httpx.Response(status_code, json=payload, request=request)


def test_external_barcode_lookup_returns_product_fields(
    client: TestClient, api_headers: dict[str, str]
) -> None:
    payload = {
        "status": 1,
        "product": {
            "product_name": "Nutella",
            "product_name_en": "Nutella EN",
            "image_url": "https://images.example/nutella.jpg",
        },
    }
    with patch("grocy.domains.products.barcode_lookup.httpx.AsyncClient") as client_cls:
        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.get = AsyncMock(return_value=_off_response(payload))
        client_cls.return_value = mock_client
        response = client.get(
            "/api/stock/barcodes/external-lookup/3017620422003",
            headers=api_headers,
        )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["name"] == "Nutella EN"
    assert body["__barcode"] == "3017620422003"
    assert body["__image_url"] == "https://images.example/nutella.jpg"
    assert body["__qu_factor_purchase_to_stock"] == 1
    assert "location_id" in body
    assert "qu_id_purchase" in body
    assert "qu_id_stock" in body
    assert "id" not in body
    products = client.get(
        "/api/objects/products",
        headers=api_headers,
        params=[("query[]", "name=Nutella EN")],
    ).json()
    assert products == []


def test_external_barcode_lookup_add_creates_product_and_barcode(
    client: TestClient, api_headers: dict[str, str], monkeypatch, tmp_path
) -> None:
    from grocy.core.config import get_settings

    monkeypatch.setattr(get_settings(), "files_root", tmp_path / "files")
    name = "Lookup Cocoa Spread"
    barcode = "9990001112223"
    payload = {
        "status": 1,
        "product": {"product_name": name, "image_url": ""},
    }
    with patch("grocy.domains.products.barcode_lookup.httpx.AsyncClient") as client_cls:
        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.get = AsyncMock(return_value=_off_response(payload))
        client_cls.return_value = mock_client
        response = client.get(
            f"/api/stock/barcodes/external-lookup/{barcode}",
            headers=api_headers,
            params={"add": "true"},
        )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["name"] == name
    assert body["__barcode"] == barcode
    assert "id" in body
    product = client.get(f"/api/objects/products/{body['id']}", headers=api_headers)
    assert product.status_code == 200
    assert product.json()["name"] == name
    barcodes = client.get(
        "/api/objects/product_barcodes",
        headers=api_headers,
        params=[("query[]", f"product_id={body['id']}")],
    ).json()
    assert [row["barcode"] for row in barcodes] == [barcode]


def test_external_barcode_lookup_not_found_returns_null(
    client: TestClient, api_headers: dict[str, str]
) -> None:
    with patch("grocy.domains.products.barcode_lookup.httpx.AsyncClient") as client_cls:
        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.get = AsyncMock(
            return_value=_off_response({"status": 0, "status_verbose": "product not found"}, 404)
        )
        client_cls.return_value = mock_client
        response = client.get(
            "/api/stock/barcodes/external-lookup/0000000000000",
            headers=api_headers,
        )
    assert response.status_code == 200, response.text
    assert response.json() is None


def test_external_barcode_lookup_requires_plugin(
    client: TestClient, api_headers: dict[str, str], monkeypatch
) -> None:
    from grocy.core.config import get_settings

    monkeypatch.setattr(get_settings(), "stock_barcode_lookup_plugin", "")
    assert (
        client.get("/api/v2/shopping-lists/items/editor", headers=api_headers).json()[
            "barcode_lookup_plugin_name"
        ]
        == ""
    )
    response = client.get(
        "/api/stock/barcodes/external-lookup/123",
        headers=api_headers,
    )
    assert response.status_code == 400
    assert response.json()["error_message"] == "No barcode lookup plugin defined"


def test_external_barcode_lookup_unknown_plugin(
    client: TestClient, api_headers: dict[str, str], monkeypatch
) -> None:
    from grocy.core.config import get_settings

    monkeypatch.setattr(get_settings(), "stock_barcode_lookup_plugin", "MissingPlugin")
    assert (
        client.get("/api/v2/shopping-lists/items/editor", headers=api_headers).json()[
            "barcode_lookup_plugin_name"
        ]
        == ""
    )
    response = client.get(
        "/api/stock/barcodes/external-lookup/123",
        headers=api_headers,
    )
    assert response.status_code == 400
    assert response.json()["error_message"] == "Plugin MissingPlugin was not found"


def test_async_user_plugin_receives_active_records_and_saved_settings(
    client: TestClient, api_headers: dict[str, str], monkeypatch, tmp_path
) -> None:
    from grocy.core.config import get_settings

    plugins = tmp_path / "plugins"
    plugins.mkdir()
    (plugins / "AsyncLookup.py").write_text("""from grocy.plugins import BaseBarcodeLookupPlugin

class AsyncLookup(BaseBarcodeLookupPlugin):
    plugin_name = "Async example"

    async def execute_lookup(self, barcode):
        return {
            "name": self.user_settings["lookup_test_name"],
            "location_id": self.locations[0]["id"],
            "qu_id_purchase": self.quantity_units[0]["id"],
            "qu_id_stock": self.quantity_units[0]["id"],
            "__qu_factor_purchase_to_stock": 1,
            "__barcode": barcode,
            "description": str(all(row["active"] == 1 for row in self.locations)),
        }
""")
    monkeypatch.setattr(get_settings(), "datapath", tmp_path)
    monkeypatch.setattr(get_settings(), "stock_barcode_lookup_plugin", "AsyncLookup")
    assert (
        client.get("/api/v2/shopping-lists/items/editor", headers=api_headers).json()[
            "barcode_lookup_plugin_name"
        ]
        == "Async example"
    )
    inactive = client.post(
        "/api/objects/locations",
        json={"name": "Inactive lookup location", "active": 0},
        headers=api_headers,
    )
    assert inactive.status_code == 200
    saved = client.put(
        "/api/user/settings/lookup_test_name", json={"value": "Async result"}, headers=api_headers
    )
    assert saved.status_code == 204
    response = client.get("/api/stock/barcodes/external-lookup/async-code", headers=api_headers)
    assert response.status_code == 200, response.text
    assert response.json()["name"] == "Async result"
    assert response.json()["__barcode"] == "async-code"
    assert response.json()["description"] == "True"


def test_open_food_facts_lookup_uses_a_preset_that_is_not_minus_one(
    client: TestClient, api_headers: dict[str, str]
) -> None:
    # Grocy's plugin keeps every preset that is not -1, also 0, so 0 fails validation.
    assert (
        client.put(
            "/api/user/settings/product_presets_location_id",
            json={"value": "0"},
            headers=api_headers,
        ).status_code
        == 204
    )
    payload = {"status": 1, "product": {"product_name": "Nutella"}}
    with patch("grocy.domains.products.barcode_lookup.httpx.AsyncClient") as client_cls:
        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.get = AsyncMock(return_value=_off_response(payload))
        client_cls.return_value = mock_client
        response = client.get(
            "/api/stock/barcodes/external-lookup/3017620422003",
            headers=api_headers,
        )
    assert response.status_code == 400, response.text
    assert response.json()["error_message"] == (
        "Provided location_id (0) is not a valid location id"
    )


def test_open_food_facts_lookup_names_the_product_in_the_request_locale(
    client: TestClient, api_headers: dict[str, str]
) -> None:
    payload = {"status": 1, "product": {"product_name": "Nutella", "product_name_de": "Nuss"}}
    with patch("grocy.domains.products.barcode_lookup.httpx.AsyncClient") as client_cls:
        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.get = AsyncMock(return_value=_off_response(payload))
        client_cls.return_value = mock_client
        response = client.get(
            "/api/stock/barcodes/external-lookup/3017620422003",
            headers={**api_headers, "Accept-Language": "de-DE,de;q=0.9"},
        )
    assert response.status_code == 200, response.text
    assert response.json()["name"] == "Nuss"
    assert "product_name_de" in mock_client.get.call_args.args[0]
