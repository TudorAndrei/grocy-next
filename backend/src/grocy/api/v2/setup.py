"""First-run setup and password login for the web UI."""

import secrets

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, text
from starlette.concurrency import run_in_threadpool

from grocy.api.auth import AuthenticatedActor
from grocy.api.session import DbSession
from grocy.core.config import get_settings, setup_token
from grocy.core.errors import ConflictError, GrocyError, UnauthorizedError
from grocy.db.models.users import ApiKey, User
from grocy.domains.users.credentials import (
    KEY_TYPE,
    SESSION_COOKIE,
    SESSION_LIFETIME,
    create_admin,
    create_api_key,
    create_session,
    has_ever_had_users,
)
from grocy.domains.users.ldap import authenticate_user as authenticate_directory_user
from grocy.domains.users.passwords import hash_password, verify_password

router = APIRouter(tags=["setup"])


class SetupBody(BaseModel):
    setup_token: str
    username: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=8, max_length=72)
    first_name: str | None = Field(default=None, max_length=255)
    last_name: str | None = Field(default=None, max_length=255)


class LoginBody(BaseModel):
    username: str
    password: str


class SetupStatus(BaseModel):
    needs_setup: bool


class SessionGrant(BaseModel):
    user_id: int
    username: str
    api_key: str


async def _issue_cookie(
    session: DbSession, user_id: int, request: Request, response: Response
) -> None:
    if get_settings().auth_mode not in {"session", "ldap"}:
        return
    token = await create_session(session, user_id)
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=SESSION_LIFETIME,
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="lax",
    )


@router.get("/setup")
async def setup_status(session: DbSession) -> SetupStatus:
    return SetupStatus(needs_setup=not await has_ever_had_users(session))


@router.post("/setup", status_code=201)
async def run_setup(
    body: SetupBody, session: DbSession, request: Request, response: Response
) -> SessionGrant:
    # POST sessions hold the SQLite write lock, so two first-run requests cannot both pass.
    if await has_ever_had_users(session):
        raise ConflictError("Setup is already complete")
    if not secrets.compare_digest(body.setup_token.strip(), setup_token()):
        raise GrocyError("Invalid setup token", status_code=403, code="forbidden")
    hashed = await run_in_threadpool(hash_password, body.password)
    user = await create_admin(
        session,
        username=body.username.strip(),
        first_name=body.first_name,
        last_name=body.last_name,
        password=hashed,
    )
    key = create_api_key(session, user.id, description="Setup wizard").api_key
    await _issue_cookie(session, user.id, request, response)
    await session.commit()
    return SessionGrant(user_id=user.id, username=user.username, api_key=key)


@router.post("/login")
async def login(
    body: LoginBody, session: DbSession, request: Request, response: Response
) -> SessionGrant:
    if get_settings().auth_mode == "reverse-proxy":
        raise GrocyError(
            "Password login is managed by the configured authentication provider",
            status_code=403,
            code="externally_managed_authentication",
        )
    if get_settings().auth_mode == "ldap":
        user = await authenticate_directory_user(session, body.username, body.password)
        valid = user is not None
    else:
        user = await session.scalar(select(User).where(User.username == body.username.strip()))
        stored = user.password if user is not None else None
        valid = await run_in_threadpool(verify_password, body.password, stored)
    if user is None or not valid:
        raise UnauthorizedError("Invalid username or password")
    key = create_api_key(session, user.id, description="Web login").api_key
    await _issue_cookie(session, user.id, request, response)
    await session.commit()
    return SessionGrant(user_id=user.id, username=user.username, api_key=key)


@router.post("/logout", status_code=204)
async def logout(actor: AuthenticatedActor, session: DbSession, request: Request) -> Response:
    if actor.api_key:
        await session.execute(
            delete(ApiKey).where(ApiKey.api_key == actor.api_key, ApiKey.key_type == KEY_TYPE)
        )
    if cookie := request.cookies.get(SESSION_COOKIE):
        await session.execute(
            text("DELETE FROM sessions WHERE session_key=:key AND user_id=:user"),
            {"key": cookie, "user": actor.user_id},
        )
    await session.commit()
    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE, httponly=True, samesite="lax")
    return response
