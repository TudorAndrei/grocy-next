import json
import re
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

CONTRACT = Path(__file__).resolve().parents[3] / "contracts" / "grocy.openapi.json"


def _norm(path: str) -> str:
    if path.startswith("/api"):
        path = path[4:]
    return re.sub(r"\{[^}]+\}", "{}", path)


def _spec_operations() -> set[tuple[str, str]]:
    spec = json.loads(CONTRACT.read_text())
    ops: set[tuple[str, str]] = set()
    for path, methods in spec["paths"].items():
        normalized = _norm(path if path.startswith("/") else f"/{path}")
        for method, _op in methods.items():
            if method in ("get", "post", "put", "delete", "patch"):
                ops.add((method.upper(), normalized))
    return ops


def _app_operations(client: TestClient) -> set[tuple[str, str]]:
    assert isinstance(client.app, FastAPI)
    paths = client.app.openapi()["paths"]
    ops: set[tuple[str, str]] = set()
    for path, methods in paths.items():
        if not path.startswith("/api/") or path.startswith("/api/v2") or path == "/api/health":
            continue
        normalized = _norm(path)
        for method in methods:
            if method in ("get", "post", "put", "delete", "patch"):
                ops.add((method.upper(), normalized))
    return ops


def test_all_grocy_openapi_operations_are_mounted(client: TestClient) -> None:
    missing = sorted(_spec_operations() - _app_operations(client))
    assert missing == [], f"Missing OpenAPI operations: {missing}"
