import json
import os
import shutil
from collections.abc import AsyncIterator, Callable, Iterator
from datetime import datetime, tzinfo
from typing import Any

import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

os.environ["GROCY_DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["GROCY_SEED_DEMO_DATA"] = "true"
os.environ["GROCY_AUTO_CREATE_SCHEMA"] = "true"
os.environ["GROCY_DEV_OPEN_API_KEY"] = "dev-key"
os.environ["GROCY_DATABASE_WAL"] = "false"
os.environ["GROCY_LABEL_PRINTER_RUN_SERVER"] = "false"
os.environ.setdefault("GROCY_USE_NATIVE_PHP", "false")

from grocy.core.config import clear_settings_cache, get_settings
from grocy.db.session import reset_engine
from grocy.main import create_app


@pytest.fixture(autouse=True)
def _reset_settings(monkeypatch, tmp_path) -> Iterator[None]:
    monkeypatch.setenv("GROCY_DATAPATH", str(tmp_path / "native-data"))
    clear_settings_cache()
    reset_engine()
    yield
    clear_settings_cache()
    reset_engine()


def _environment_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (list, dict)):
        return json.dumps(value)
    return str(value)


@pytest.fixture
def configure(monkeypatch) -> Callable[..., None]:
    """Set Grocy settings as environment variables, as a deployment sets them.

    The next settings read validates them; None removes a setting.
    """

    def apply(**values: Any) -> None:
        for name, value in values.items():
            variable = "GROCY_" + name.upper()
            if value is None:
                monkeypatch.delenv(variable, raising=False)
            else:
                monkeypatch.setenv(variable, _environment_value(value))
        clear_settings_cache()

    return apply


@pytest.fixture
def server_clock(monkeypatch) -> Callable[[datetime], None]:
    """Stop the server clock at a server-local time without a zone."""
    from grocy.core import time

    def freeze(moment: datetime) -> None:
        current = moment.replace(tzinfo=time.server_timezone())

        class FrozenDatetime(datetime):
            @classmethod
            def now(cls, tz: tzinfo | None = None) -> datetime:  # ty: ignore[invalid-method-override]
                return current.astimezone(tz) if tz is not None else moment

        monkeypatch.setattr(time, "datetime", FrozenDatetime)

    return freeze


@pytest.fixture
def api_headers() -> dict[str, str]:
    return {"GROCY-API-KEY": "dev-key"}


@pytest.fixture
def client() -> Iterator[TestClient]:
    clear_settings_cache()
    reset_engine()
    with TestClient(create_app()) as test_client:
        test_client.options("/api/system/info")
        yield test_client


@pytest_asyncio.fixture
async def session() -> AsyncIterator[AsyncSession]:
    from sqlalchemy.pool import StaticPool

    from grocy.db.models import Base

    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as db:
        yield db
    await engine.dispose()


@pytest.fixture
def user_headers(client: TestClient, api_headers: dict[str, str], configure):
    """Create a user with exactly the given permission ids and return its API key headers."""
    configure(default_permissions=[])
    created = 0

    def make(permissions: list[int]) -> dict[str, str]:
        nonlocal created
        created += 1
        name = f"limited{created}"
        body = {"username": name, "password": "secret"}
        assert client.post("/api/users", headers=api_headers, json=body).status_code == 204
        users = client.get("/api/users", headers=api_headers).json()
        user_id = next(user["id"] for user in users if user["username"] == name)
        key = client.post("/api/v2/api-keys", headers=api_headers, json={"user_id": user_id})
        grant = client.put(
            f"/api/users/{user_id}/permissions",
            headers=api_headers,
            json={"permissions": permissions},
        )
        assert grant.status_code == 204
        return {"GROCY-API-KEY": key.json()["api_key"]}

    return make


@pytest.fixture
def php_http_settings(request):
    target = getattr(request.node, "callspec", None)
    if (
        target is not None
        and target.params.get("api") == "local"
        and not get_settings().use_native_php
    ):
        pytest.skip("PHP interpreter output is checked only on the reference runtime")
    return request.getfixturevalue("_php_reference_http_settings")


@pytest.fixture(scope="session")
def _php_reference_http_settings(tmp_path_factory):
    from php_runtime import read_http_settings

    executable = get_settings().php_executable
    if shutil.which(executable) is None:
        pytest.skip("The optional PHP reference runtime is not installed")
    return read_http_settings(executable, tmp_path_factory.mktemp("php-http-settings"))


@pytest.fixture
def ldap_directory(tmp_path):
    from ldap_server import directory

    with directory(tmp_path / "ldap") as settings:
        yield settings


@pytest.fixture(params=["ldaps", "starttls"])
def ldap_encrypted_directory(tmp_path, request):
    from ldap_server import directory

    with directory(tmp_path / "ldap", request.param) as settings:
        yield settings
