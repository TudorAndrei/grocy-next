from fastapi import APIRouter, Request, Response

from grocy.api.auth import CurrentActor
from grocy.api.session import DbSession
from grocy.compatibility.input import database_errors, json_body
from grocy.compatibility.php import PhpJSONResponse
from grocy.domains.objects.service import GenericObjectsService

router = APIRouter(tags=["objects"])


@router.get("/api/objects/{entity}")
async def list_objects(
    entity: str, request: Request, _actor: CurrentActor, session: DbSession
) -> Response:
    return PhpJSONResponse(
        await GenericObjectsService(session).read_objects(
            entity, query_string=request.scope["query_string"]
        )
    )


@router.post("/api/objects/{entity}")
async def create_object(
    entity: str, request: Request, _actor: CurrentActor, session: DbSession
) -> dict[str, str]:
    async with database_errors(session):
        service = GenericObjectsService(session)
        service.require_writable(entity)
        return await service.create_entity(entity, await json_body(request))


@router.get("/api/objects/{entity}/{object_id}")
async def get_object(
    entity: str, object_id: str, _actor: CurrentActor, session: DbSession
) -> Response:
    return PhpJSONResponse(await GenericObjectsService(session).read_objects(entity, object_id))


@router.put("/api/objects/{entity}/{object_id}", status_code=204)
async def update_object(
    entity: str, object_id: str, request: Request, _actor: CurrentActor, session: DbSession
) -> Response:
    async with database_errors(session):
        service = GenericObjectsService(session)
        service.require_writable(entity)
        await service.update_entity(entity, object_id, await json_body(request))
    return Response(status_code=204)


@router.delete("/api/objects/{entity}/{object_id}", status_code=204)
async def delete_object(
    entity: str, object_id: str, _actor: CurrentActor, session: DbSession
) -> Response:
    async with database_errors(session, status_code=500):
        await GenericObjectsService(session).delete_entity(entity, object_id)
    return Response(status_code=204)
