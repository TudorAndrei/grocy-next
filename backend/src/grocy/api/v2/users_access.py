"""Native user/access presentation extensions; existing API writes keep their own grants."""

from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel

from grocy.api.v2.schemas import Row, SqlValue, UserField, UserFieldValue, UserRow
from grocy.core.auth import AuthenticatedActor
from grocy.core.deps import DbSession
from grocy.domains.users.presentation import UsersPresentation

router = APIRouter(tags=["users", "access"])


class UsersOverview(BaseModel):
    users: list[UserRow]
    fields: list[UserField]
    values: list[UserFieldValue]
    current_user_id: int
    externally_managed_authentication: bool
    show_permissions: bool


class UserFormContext(BaseModel):
    user: UserRow | None
    fields: list[UserField]
    # Values of user-defined fields, keyed by field name.
    values: dict[str, Any]
    current_user_id: int
    externally_managed_authentication: bool
    password_controls: bool
    hidden_password: bool


class UserPermission(BaseModel):
    id: int
    user_id: int
    permission_name: str
    permission_id: int
    has_permission: SqlValue
    parent: SqlValue


class UserPermissionsContext(BaseModel):
    user: UserRow
    permissions: list[UserPermission]
    current_user_id: int


class ApiKeyRecord(Row):
    """An `api_keys` row."""

    id: int
    api_key: str
    user_id: int


class ApiKeysContext(BaseModel):
    keys: list[ApiKeyRecord]
    users: list[UserRow]
    selected_key_id: int | str


class CreatedApiKey(BaseModel):
    id: int


@router.get("/users/overview")
async def users_overview(actor: AuthenticatedActor, session: DbSession) -> UsersOverview:
    return UsersOverview.model_validate(await UsersPresentation(session).overview(actor))


@router.get("/users/{user_id}/form-context")
async def user_form_context(
    user_id: str, actor: AuthenticatedActor, session: DbSession
) -> UserFormContext:
    return UserFormContext.model_validate(
        await UsersPresentation(session).form(actor, None if user_id == "new" else user_id)
    )


@router.get("/users/{user_id}/permissions-context")
async def user_permissions_context(
    user_id: str, actor: AuthenticatedActor, session: DbSession
) -> UserPermissionsContext:
    return UserPermissionsContext.model_validate(
        await UsersPresentation(session).permissions(actor, user_id)
    )


@router.get("/access/api-keys-context")
async def api_keys_context(
    actor: AuthenticatedActor, session: DbSession, request: Request
) -> ApiKeysContext:
    return ApiKeysContext.model_validate(
        await UsersPresentation(session).keys(actor, request.scope["query_string"])
    )


@router.get("/access/api-keys/new")
async def native_create_key(
    actor: AuthenticatedActor, session: DbSession, request: Request
) -> CreatedApiKey:
    return CreatedApiKey.model_validate(
        await UsersPresentation(session).create_key(actor, request.scope["query_string"])
    )
