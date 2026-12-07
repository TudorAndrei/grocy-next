"""One owner for userfield definitions, values and exposed entities (Grocy UserfieldsService)."""

from collections.abc import Iterable, Mapping
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from grocy.compatibility.php import find, loose_key
from grocy.core.errors import GrocyError, NotFoundError
from grocy.db.rows import row, rows, value
from grocy.vendor import openapi_specification

# UserfieldsService constants are returned in declaration order by GetClassConstants.
FIELD_TYPES = (
    "checkbox",
    "date",
    "datetime",
    "number-integral",
    "number-decimal",
    "number-currency",
    "file",
    "image",
    "link",
    "link-with-title",
    "preset-checklist",
    "preset-list",
    "text-single-line",
    "text-multi-line",
)
EDITOR_COLUMNS = "id,name,caption,type,input_required,default_value,config"
USER_ENTITY_PREFIX = "userentity-"
_ORDER = " ORDER BY sort_number,name COLLATE NOCASE"


def exposed_entities() -> list[str]:
    return openapi_specification()["components"]["schemas"]["ExposedEntity"]["enum"]


async def entities(session: AsyncSession) -> list[str]:
    """UserfieldsService::GetEntities before sorting: exposed, user entities, then users."""
    names = await rows(session, "SELECT name FROM userentities ORDER BY name COLLATE NOCASE")
    return [
        *exposed_entities(),
        *(USER_ENTITY_PREFIX + str(entry["name"]) for entry in names),
        "users",
    ]


async def require_entity(session: AsyncSession, entity: str) -> None:
    if entity in exposed_entities() or entity == "users":
        return
    if entity.startswith(USER_ENTITY_PREFIX) and await value(
        session,
        "SELECT 1 FROM userentities WHERE name=:name",
        {"name": entity.removeprefix(USER_ENTITY_PREFIX)},
    ):
        return
    raise GrocyError("Entity does not exist or is not exposed", code=None)


async def fields(
    session: AsyncSession,
    entity: str | None = None,
    *,
    columns: str = "*",
    table_columns_only: bool = False,
) -> list[dict[str, Any]]:
    """Field definitions in Grocy order: sort_number, then name without case."""
    filters = []
    if entity is not None:
        filters.append("entity=:entity")
    if table_columns_only:
        filters.append("show_as_column_in_tables=1")
    where = " WHERE " + " AND ".join(filters) if filters else ""
    return await rows(
        session,
        f"SELECT {columns} FROM userfields{where}{_ORDER}",
        {"entity": entity} if entity is not None else None,
    )


async def value_rows(session: AsyncSession, entity: str) -> list[dict[str, Any]]:
    return await rows(
        session,
        "SELECT object_id,name,value FROM userfield_values_resolved "
        "WHERE entity=:entity ORDER BY name COLLATE NOCASE",
        {"entity": entity},
    )


class ObjectValues:
    """Saved values of one entity, grouped by object with PHP loose id comparison."""

    def __init__(self, saved: Iterable[Mapping[str, Any]]) -> None:
        self._by_object: dict[Any, list[dict[str, Any]]] = {}
        for entry in saved:
            self._by_object.setdefault(loose_key(entry["object_id"]), []).append(dict(entry))

    def saved(self, object_id: Any) -> dict[str, Any]:
        return {
            entry["name"]: entry["value"] for entry in self._by_object.get(loose_key(object_id), [])
        }

    def value(self, object_id: Any, name: str) -> Any:
        entry = find(self._by_object.get(loose_key(object_id), []), "name", name)
        return None if entry is None else entry["value"]

    def for_fields(
        self, object_id: Any, names: Iterable[str], *, missing_as_null: bool = False
    ) -> dict[str, Any]:
        """Values in field order; unsaved fields are left out or, with missing_as_null, None."""
        saved = self._by_object.get(loose_key(object_id), [])
        result = {}
        for name in names:
            entry = find(saved, "name", name)
            if entry is not None:
                result[name] = entry["value"]
            elif missing_as_null:
                result[name] = None
        return result


async def values_by_object(session: AsyncSession, entity: str) -> ObjectValues:
    return ObjectValues(await value_rows(session, entity))


async def values(session: AsyncSession, entity: str, object_id: int | str) -> dict[str, Any]:
    """UserfieldsService::GetValues: every field of the entity, None when unsaved."""
    await require_entity(session, entity)
    names = [field["name"] for field in await fields(session, entity, columns="name")]
    saved = await rows(
        session,
        "SELECT object_id,name,value FROM userfield_values_resolved "
        "WHERE entity=:entity AND object_id=:object_id ORDER BY name COLLATE NOCASE",
        {"entity": entity, "object_id": str(object_id)},
    )
    return ObjectValues(saved).for_fields(object_id, names, missing_as_null=True)


async def write_values(
    session: AsyncSession, entity: str, object_id: int | str, values: dict[str, Any]
) -> None:
    """UserfieldsService::SetValues.

    Grocy saves each field with its own statement outside a transaction, so an
    unknown field name leaves the fields before it saved. Commit per field to keep that.
    """
    await require_entity(session, entity)
    ids = {field["name"]: field["id"] for field in await fields(session, entity, columns="id,name")}
    for name, entry in values.items():
        if name not in ids:
            raise GrocyError(
                f"Field {name} is not a valid userfield of the given entity", code=None
            )
        column = "value_id" if isinstance(entry, (dict, list)) else "value"
        parameters = {
            "field_id": ids[name],
            "object_id": str(object_id),
            "value": None if isinstance(entry, (dict, list)) else entry,
        }
        existing = await value(
            session,
            "SELECT id FROM userfield_values WHERE field_id=:field_id AND object_id=:object_id",
            parameters,
        )
        if existing is None:
            await session.execute(
                text(
                    f"INSERT INTO userfield_values(field_id,object_id,{column}) "
                    "VALUES (:field_id,:object_id,:value)"
                ),
                parameters,
            )
        else:
            await session.execute(
                text(f"UPDATE userfield_values SET {column}=:value WHERE id=:id"),
                {"value": parameters["value"], "id": existing},
            )
        await session.commit()


def field_response(values: dict[str, Any]) -> dict[str, Any] | list[Any]:
    """PHP json_encode writes an array with keys 0..n-1 as a JSON list."""
    if list(values) == [str(index) for index in range(len(values))]:
        return list(values.values())
    return values


async def catalog(session: AsyncSession) -> dict[str, list[str]]:
    return {"entities": sorted(await entities(session)), "field_types": list(FIELD_TYPES)}


async def userobjects_context(session: AsyncSession, name: str) -> dict[str, Any]:
    userentity = await row(
        session,
        "SELECT id,name,caption,description,show_in_sidebar_menu,icon_css_class "
        "FROM userentities WHERE name=:name LIMIT 1",
        {"name": name},
    )
    if userentity is None:
        raise NotFoundError("Userentity not found")
    namespace = USER_ENTITY_PREFIX + name
    definitions = await fields(session, namespace)
    objects = await rows(
        session,
        "SELECT id,userentity_id FROM userobjects WHERE userentity_id=:id",
        {"id": userentity["id"]},
    )
    saved = await values_by_object(session, namespace)
    names = [field["name"] for field in definitions]
    return {
        "userentity": userentity,
        "fields": definitions,
        "rows": [
            {
                "id": entry["id"],
                "userentity_id": entry["userentity_id"],
                "values": saved.for_fields(entry["id"], names),
            }
            for entry in objects
        ],
    }
