from typing import Any

from fastapi import APIRouter, Request, Response

from grocy.api.auth import CurrentActor
from grocy.api.session import DbSession
from grocy.compatibility.input import database_errors, json_body
from grocy.domains.custom_data import service as custom_data

router = APIRouter(tags=["userfields"])


@router.get("/api/userfields/{entity}/{object_id}")
async def get_userfields(
    entity: str, object_id: str, _actor: CurrentActor, session: DbSession
) -> dict[str, Any] | list[Any]:
    return custom_data.field_response(await custom_data.values(session, entity, object_id))


@router.put("/api/userfields/{entity}/{object_id}", status_code=204)
async def put_userfields(
    entity: str, object_id: str, request: Request, _actor: CurrentActor, session: DbSession
) -> Response:
    async with database_errors(session):
        await custom_data.write_values(session, entity, object_id, await json_body(request))
    return Response(status_code=204)
