"""Native user/access presentation extensions; existing API writes keep their own grants."""

from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel
from sqlalchemy.exc import DBAPIError

from grocy.api.auth import AuthenticatedActor
from grocy.api.v2.schemas import Row, SqlValue, UserField, UserFieldValue, UserRow
from grocy.compatibility.input import database_error
from grocy.compatibility.lessql import query_parameters
from grocy.compatibility.php import argument_error
from grocy.core.auth import DbSession
from grocy.domains.users.credentials import create_native_key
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
    """Grocy creates the key on this GET (ApiKeyService::CreateApiKey); keep that contract."""
    description = query_parameters(request.scope["query_string"]).get("description")
    if description is not None and not isinstance(description, str):
        raise argument_error(
            "Grocy\\Services\\ApiKeyService::CreateApiKey", 2, "description", "?string", description
        )
    try:
        identity, _ = await create_native_key(session, actor.user_id, description=description)
        await session.commit()
        session.expire_all()
    except DBAPIError as error:
        await session.rollback()
        raise database_error(error) from error
    return CreatedApiKey.model_validate({"id": identity})
