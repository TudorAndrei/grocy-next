"""Users, permissions and API keys."""

from datetime import datetime

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from grocy.api.auth import AuthenticatedActor, CurrentActor
from grocy.api.session import DbSession
from grocy.api.v2.schemas import FieldValues, Row, SqlValue, UserField, UserFieldValue, UserRow
from grocy.compatibility.input import database_errors
from grocy.compatibility.lessql import query_parameters
from grocy.compatibility.php import argument_error
from grocy.core.permissions import PERMISSIONS
from grocy.domains.users import credentials
from grocy.domains.users.presentation import UsersPresentation

router = APIRouter(tags=["access"])


class CreateKey(BaseModel):
    user_id: int
    description: str | None = None
    expires: datetime | None = None


class ApiKeyRow(BaseModel):
    id: int
    user_id: int
    description: str | None
    expires: str | None


class CreatedKey(BaseModel):
    id: int
    api_key: str
    user_id: int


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
    values: FieldValues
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


@router.get("/user/permissions")
async def own_permissions(actor: AuthenticatedActor) -> dict[str, bool]:
    return {
        name: actor.is_admin or name in actor.permissions for name, _parent in PERMISSIONS.values()
    }


@router.get("/api-keys")
async def list_keys(actor: CurrentActor, session: DbSession) -> list[ApiKeyRow]:
    actor.require("ADMIN")
    return [
        ApiKeyRow(
            id=row.id,
            user_id=row.user_id,
            description=row.description,
            expires=row.expires.isoformat() if row.expires else None,
        )
        for row in await credentials.application_keys(session)
    ]


@router.post("/api-keys")
async def create_key(body: CreateKey, actor: CurrentActor, session: DbSession) -> CreatedKey:
    actor.require("ADMIN")
    row = await credentials.create_user_key(
        session, body.user_id, description=body.description, expires=body.expires
    )
    await session.commit()
    return CreatedKey(id=row.id, api_key=row.api_key, user_id=row.user_id)


@router.delete("/api-keys/{key_id}")
async def delete_key(key_id: int, actor: CurrentActor, session: DbSession) -> Response:
    actor.require("ADMIN")
    await credentials.delete_key(session, key_id, current_key=actor.api_key)
    await session.commit()
    return Response(status_code=204)


@router.get("/users/overview", tags=["users"])
async def users_overview(actor: AuthenticatedActor, session: DbSession) -> UsersOverview:
    return UsersOverview.model_validate(await UsersPresentation(session).overview(actor))


@router.get("/users/{user_id}/form-context", tags=["users"])
async def user_form_context(
    user_id: str, actor: AuthenticatedActor, session: DbSession
) -> UserFormContext:
    return UserFormContext.model_validate(
        await UsersPresentation(session).form(actor, None if user_id == "new" else user_id)
    )


@router.get("/users/{user_id}/permissions-context", tags=["users"])
async def user_permissions_context(
    user_id: str, actor: AuthenticatedActor, session: DbSession
) -> UserPermissionsContext:
    return UserPermissionsContext.model_validate(
        await UsersPresentation(session).permissions(actor, user_id)
    )


@router.get("/access/api-keys-context", tags=["users"])
async def api_keys_context(
    actor: AuthenticatedActor, session: DbSession, request: Request
) -> ApiKeysContext:
    return ApiKeysContext.model_validate(
        await UsersPresentation(session).keys(actor, request.scope["query_string"])
    )


@router.get("/access/api-keys/new", tags=["users"])
async def native_create_key(
    actor: AuthenticatedActor, session: DbSession, request: Request
) -> CreatedApiKey:
    """Grocy creates the key on this GET (ApiKeyService::CreateApiKey); keep that contract."""
    description = query_parameters(request.scope["query_string"]).get("description")
    if description is not None and not isinstance(description, str):
        raise argument_error(
            "Grocy\\Services\\ApiKeyService::CreateApiKey", 2, "description", "?string", description
        )
    async with database_errors(session):
        identity, _ = await credentials.create_native_key(
            session, actor.user_id, description=description
        )
        await session.commit()
        session.expire_all()
    return CreatedApiKey.model_validate({"id": identity})
