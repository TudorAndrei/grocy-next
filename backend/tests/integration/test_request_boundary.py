import base64
import json
import sqlite3

from fastapi import FastAPI, Response
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request


def _integrity_error() -> IntegrityError:
    connection = sqlite3.connect(":memory:")
    connection.execute("CREATE TABLE t (v UNIQUE)")
    connection.execute("INSERT INTO t VALUES (1)")
    try:
        connection.execute("INSERT INTO t VALUES (1)")
    except sqlite3.IntegrityError as error:
        return IntegrityError("INSERT INTO t VALUES (1)", {}, error)
    raise AssertionError("The second insert must fail")


def test_legacy_api_answers_an_integrity_error_with_the_pdo_message(
    client: TestClient, api_headers: dict[str, str]
) -> None:
    async def fail() -> None:
        raise _integrity_error()

    app = client.app
    assert isinstance(app, FastAPI)
    app.add_api_route("/api/raise-integrity", fail)
    app.add_api_route("/api/v2/raise-integrity", fail)

    legacy = client.get("/api/raise-integrity", headers=api_headers)
    assert legacy.status_code == 500
    assert legacy.json()["error_message"].startswith(
        "SQLSTATE[23000]: Integrity constraint violation: 19 UNIQUE constraint failed"
    )
    v2 = client.get("/api/v2/raise-integrity", headers=api_headers)
    assert v2.status_code == 409
    assert v2.json()["error_code"] == "constraint_conflict"


async def test_native_calendar_secret_is_read_below_a_base_path(
    session: AsyncSession, monkeypatch
) -> None:
    from grocy.api import auth
    from grocy.core.config import get_settings
    from grocy.core.request_context import set_api_path
    from grocy.db.models.users import ApiKey, User

    session.add(User(id=1, username="admin", password=""))
    session.add(ApiKey(api_key="calendar-secret", user_id=1, key_type="calendar"))
    await session.commit()

    async def php_authenticate(*_args, **_kwargs) -> Response:
        body = {
            "selected": False,
            "header": None,
            "query_key": None,
            "secret": base64.b64encode(b"calendar-secret").decode(),
        }
        return Response(json.dumps(body), status_code=200)

    monkeypatch.setattr(get_settings(), "use_native_php", True)
    monkeypatch.setattr(auth, "native_action_response", php_authenticate)
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/grocy/api/calendar/ical",
        "root_path": "",
        "query_string": b"secret=calendar-secret",
        "headers": [],
        "state": {},
    }
    set_api_path(scope, "/api/calendar/ical")

    actor = await auth.authenticate_request(Request(scope), session)

    assert actor.user_id == 1
