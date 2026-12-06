import json
from typing import Any

from fastapi.testclient import TestClient

MCP_HEADERS = {"Accept": "application/json, text/event-stream"}
INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "pytest", "version": "1"},
    },
}


def _rpc(client: TestClient, headers: dict[str, str], method: str, params: dict | None = None):
    body = {"jsonrpc": "2.0", "id": 7, "method": method, "params": params or {}}
    response = client.post("/api/v2/mcp/", headers={**MCP_HEADERS, **headers}, json=body)
    assert response.status_code == 200, response.text
    return _message(response.text)


def _message(text: str) -> dict[str, Any]:
    if text.lstrip().startswith("{"):
        return json.loads(text)
    data = [
        line.removeprefix("data:").strip() for line in text.splitlines() if line.startswith("data:")
    ]
    return json.loads(data[-1])


def _call(client: TestClient, headers: dict[str, str], tool: str, **arguments: Any):
    return _rpc(client, headers, "tools/call", {"name": tool, "arguments": arguments})


def test_streamable_http_initializes_and_lists_every_tool(
    client: TestClient, api_headers: dict[str, str]
) -> None:
    response = client.post("/api/v2/mcp/", headers={**MCP_HEADERS, **api_headers}, json=INITIALIZE)
    assert response.status_code == 200, response.text
    assert _message(response.text)["result"]["serverInfo"]["name"] == "grocy-next"
    listed = {tool["name"] for tool in _rpc(client, api_headers, "tools/list")["result"]["tools"]}
    assert {"products_search", "inventory_purchase", "shopping_lists_list"} <= listed
    catalog = client.get("/api/v2/mcp/tools", headers=api_headers).json()["tools"]
    assert listed == set(catalog)


def test_the_endpoint_answers_with_and_without_the_trailing_slash(
    client: TestClient, api_headers: dict[str, str]
) -> None:
    for path in ("/api/v2/mcp", "/api/v2/mcp/"):
        response = client.post(
            path,
            headers={**MCP_HEADERS, **api_headers},
            json=INITIALIZE,
            follow_redirects=False,
        )
        assert response.status_code == 200, (path, response.status_code)


def test_tool_calls_use_the_actor_of_the_request_key(
    client: TestClient, api_headers: dict[str, str]
) -> None:
    result = _call(client, api_headers, "products_get", product_id=1)["result"]
    assert result["isError"] is False
    assert result["structuredContent"]["name"] == "Greek Yogurt"
    bearer = {"Authorization": "Bearer dev-key"}
    assert _call(client, bearer, "products_get", product_id=1)["result"]["isError"] is False


def test_http_tool_writes_are_attributed_to_the_calling_user(
    client: TestClient, api_headers: dict[str, str], user_headers
) -> None:
    # Permission ids: STOCK 7 (with its children) and CHORE_TRACK_EXECUTION 24.
    headers = user_headers([24])
    result = _call(client, headers, "chore_execute", chore_id=1)["result"]
    assert result["isError"] is False
    content = result["structuredContent"]
    assert content.get("result", content)["done_by_user_id"] > 1


def test_requests_without_a_valid_key_are_rejected_before_any_session(
    client: TestClient,
) -> None:
    missing = client.post("/api/v2/mcp/", headers=MCP_HEADERS, json=INITIALIZE)
    assert missing.status_code == 401
    wrong = client.post(
        "/api/v2/mcp/", headers={**MCP_HEADERS, "GROCY-API-KEY": "nope"}, json=INITIALIZE
    )
    assert wrong.status_code == 401
    bearer = client.post(
        "/api/v2/mcp/", headers={**MCP_HEADERS, "Authorization": "Bearer nope"}, json=INITIALIZE
    )
    assert bearer.status_code == 401


def test_http_transport_enforces_tool_permissions(client: TestClient, user_headers) -> None:
    reader = user_headers([7])
    assert _call(client, reader, "products_get", product_id=1)["result"]["isError"] is False
    denied = _call(client, reader, "nutrition_upsert", product_id=1, payload={})
    assert denied["result"]["isError"] is True
    assert "Permission denied" in json.dumps(denied)
    stock_only = _call(client, reader, "recipe_nutrition_totals", recipe_id=1)
    assert stock_only["result"]["isError"] is True


def test_the_custom_call_route_keeps_working_beside_the_standard_transport(
    client: TestClient, api_headers: dict[str, str]
) -> None:
    tools = client.get("/api/v2/mcp/tools", headers=api_headers).json()["tools"]
    assert "products_get" in tools
    called = client.post(
        "/api/v2/mcp/call",
        headers=api_headers,
        json={"tool": "products_get", "arguments": {"product_id": 1}},
    )
    assert called.json()["name"] == "Greek Yogurt"


def test_the_transport_is_absent_when_mcp_is_disabled(monkeypatch) -> None:
    from grocy.core.config import clear_settings_cache
    from grocy.main import create_app

    monkeypatch.setenv("GROCY_MCP_ENABLED", "false")
    clear_settings_cache()
    with TestClient(create_app()) as client:
        response = client.post(
            "/api/v2/mcp/", headers={**MCP_HEADERS, "GROCY-API-KEY": "dev-key"}, json=INITIALIZE
        )
        assert response.status_code == 404
        called = client.post(
            "/api/v2/mcp/call",
            headers={"GROCY-API-KEY": "dev-key"},
            json={"tool": "products_get", "arguments": {"product_id": 1}},
        )
        assert called.status_code == 503


def test_unknown_paths_below_the_endpoint_do_not_reach_other_routes(
    client: TestClient, api_headers: dict[str, str]
) -> None:
    response = client.get("/api/v2/mcp/unknown", headers={**MCP_HEADERS, **api_headers})
    assert response.status_code == 404
