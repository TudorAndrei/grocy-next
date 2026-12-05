"""Authenticated presentation reads for native custom-data pages."""

from fastapi import APIRouter
from pydantic import BaseModel

from grocy.api.v2.schemas import SqlValue, UserField
from grocy.core.auth import AuthenticatedActor
from grocy.core.deps import DbSession
from grocy.domains.catalog.custom_data import (
    custom_data_catalog,
    custom_data_fields,
    userobjects_context,
)

router = APIRouter(tags=["custom-data"])


class CustomDataCatalog(BaseModel):
    entities: list[str]
    field_types: list[str]


class UserEntity(BaseModel):
    id: int
    name: str
    caption: str | None
    description: str | None
    show_in_sidebar_menu: SqlValue
    icon_css_class: str | None


class UserObject(BaseModel):
    id: int
    userentity_id: int
    # Values of the entity's user-defined fields that are set, keyed by field name.
    values: dict[str, SqlValue]


class UserObjectsContext(BaseModel):
    userentity: UserEntity
    fields: list[UserField]
    rows: list[UserObject]


@router.get("/custom-data/catalog")
async def catalog(_actor: AuthenticatedActor, session: DbSession) -> CustomDataCatalog:
    return CustomDataCatalog.model_validate(await custom_data_catalog(session))


@router.get("/custom-data/userobjects/{name}")
async def userobjects(
    name: str, _actor: AuthenticatedActor, session: DbSession
) -> UserObjectsContext:
    return UserObjectsContext.model_validate(await userobjects_context(session, name))


@router.get("/custom-data/fields")
async def fields(_actor: AuthenticatedActor, session: DbSession) -> list[UserField]:
    return [UserField.model_validate(row) for row in await custom_data_fields(session)]
