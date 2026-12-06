from fastapi import APIRouter
from pydantic import BaseModel

from grocy import __version__
from grocy.core.routing import HEALTH_PATH

router = APIRouter(tags=["system"])


class HealthResponse(BaseModel):
    status: str
    version: str
    service: str


@router.get(HEALTH_PATH, response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(status="ok", version=__version__, service="grocy-next")
