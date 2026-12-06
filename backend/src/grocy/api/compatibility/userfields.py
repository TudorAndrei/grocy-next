from typing import Any

from fastapi import APIRouter, Request, Response
from sqlalchemy.exc import DBAPIError

from grocy.api.auth import CurrentActor
from grocy.compatibility.input import database_error, json_body
from grocy.core.auth import DbSession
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
    try:
        await custom_data.write_values(session, entity, object_id, await json_body(request))
    except DBAPIError as error:
        await session.rollback()
        raise database_error(error) from error
    return Response(status_code=204)
