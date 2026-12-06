"""First-run setup and password login for the web UI."""

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field

from grocy.api.auth import AuthenticatedActor
from grocy.api.session import DbSession
from grocy.core.config import get_settings
from grocy.core.errors import GrocyError, UnauthorizedError
from grocy.domains.users.credentials import (
    SESSION_COOKIE,
    SESSION_LIFETIME,
    create_api_key,
    create_first_admin,
    create_session,
    end_login,
    has_ever_had_users,
    password_login,
)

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
    user = await create_first_admin(
        session,
        body.setup_token,
        username=body.username,
        password=body.password,
        first_name=body.first_name,
        last_name=body.last_name,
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
    user = await password_login(session, body.username, body.password)
    if user is None:
        raise UnauthorizedError("Invalid username or password")
    key = create_api_key(session, user.id, description="Web login").api_key
    await _issue_cookie(session, user.id, request, response)
    await session.commit()
    return SessionGrant(user_id=user.id, username=user.username, api_key=key)


@router.post("/logout", status_code=204)
async def logout(actor: AuthenticatedActor, session: DbSession, request: Request) -> Response:
    await end_login(
        session,
        actor.user_id,
        api_key=actor.api_key,
        session_key=request.cookies.get(SESSION_COOKIE),
    )
    await session.commit()
    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE, httponly=True, samesite="lax")
    return response
