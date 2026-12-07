"""Native form authentication and session staging, separate from JSON API-key login."""

from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from grocy.compatibility.input import database_error
from grocy.compatibility.php import (
    argument_error,
    loose_equals,
    pdo_bound,
    php_error,
    php_string,
    reject_quoted_array,
)
from grocy.core.config import get_settings
from grocy.core.errors import GrocyError
from grocy.domains.users.credentials import PERMANENT_SESSION_EXPIRY, create_session
from grocy.domains.users.ldap import authenticate_native_user
from grocy.domains.users.passwords import hash_password, needs_rehash, verify_password


def _condition(column: str, value: Any) -> tuple[str, dict[str, Any]]:
    # LessQL Database::is uses numeric key 0 for a single-element array,
    # but all values for larger arrays. PDO::quote truncates a string at NUL.
    values = [value]
    if isinstance(value, dict):
        values = [value.get(0)] if len(value) == 1 else list(value.values())
    clauses, bindings = [], {}
    for index, item in enumerate(values):
        if item is None:
            clauses.append(column + " IS NULL")
        else:
            reject_quoted_array(item)
            name = "value" + str(index)
            bindings[name] = php_string(pdo_bound(item)).encode("utf-8", "surrogateescape")
            clauses.append(column + "=CAST(:" + name + " AS TEXT)")
    return " OR ".join(clauses) if clauses else "0=1", bindings


def _rehash(password: str) -> str:
    if "\x00" in password:
        raise php_error("password_hash(): Argument #1 ($password) must not contain any null bytes")
    return hash_password(password)


@dataclass(frozen=True)
class NativeLoginResult:
    key: str | None = None
    error: GrocyError | None = None


async def login(session: AsyncSession, parameters: dict[Any, Any] | None) -> NativeLoginResult:
    settings = get_settings()
    if parameters is None:
        raise argument_error(
            settings.auth_mode.middleware + "::ProcessLogin", 1, "postParams", "array", None
        )
    if not settings.auth_mode.has_native_login:
        raise php_error("Not implemented")
    username, password = parameters.get("username"), parameters.get("password")
    user_id = None
    stored = None
    if settings.auth_mode.uses_directory:
        user = await authenticate_native_user(session, username, password)
        user_id = user.id if user is not None else None
    elif username is not None and password is not None:
        where, values = _condition("username", username)
        user = (
            (
                await session.execute(
                    text("SELECT id,password FROM users WHERE " + where + " LIMIT 1"), values
                )
            )
            .mappings()
            .first()
        )
        if user is not None:
            if isinstance(password, dict):
                raise php_error(
                    "password_verify(): Argument #1 ($password) must be of type string, array given"
                )
            stored = user["password"]
            if isinstance(stored, str) and await run_in_threadpool(
                verify_password, php_string(password), stored
            ):
                user_id = user["id"]
    if user_id is None:
        return NativeLoginResult()
    key = await create_session(
        session,
        user_id,
        PERMANENT_SESSION_EXPIRY if loose_equals(parameters.get("stay_logged_in"), "on") else None,
    )
    # Source creates the session and sends its cookie before a possible rehash error.
    await session.commit()
    if stored is not None and needs_rehash(stored):
        try:
            hashed = await run_in_threadpool(_rehash, php_string(password))
            await session.execute(
                text("UPDATE users SET password=:hash WHERE id=:id"),
                {"hash": hashed, "id": user_id},
            )
            await session.commit()
        except GrocyError as error:
            return NativeLoginResult(key, error)
        except DBAPIError as error:
            await session.rollback()
            return NativeLoginResult(key, php_error(database_error(error).message))
    return NativeLoginResult(key)


async def logout(session: AsyncSession, cookie: Any) -> None:
    where, values = _condition("session_key", cookie)
    try:
        await session.execute(text("DELETE FROM sessions WHERE " + where), values)
        await session.commit()
    except DBAPIError as error:
        await session.rollback()
        raise php_error(database_error(error).message) from error
