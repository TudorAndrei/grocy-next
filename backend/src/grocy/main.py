from fastapi import FastAPI
from fastmcp.utilities.lifespan import combine_lifespans
from sqlalchemy.exc import DBAPIError, IntegrityError
from starlette.exceptions import HTTPException

from grocy import __version__
from grocy.api.compatibility import router as compatibility_router
from grocy.api.legacy_http import legacy_http_error
from grocy.api.middleware import add_middleware
from grocy.api.v2 import router as v2_router
from grocy.compatibility.input import database_error
from grocy.compatibility.php import php_error
from grocy.core.config import get_settings
from grocy.core.errors import GrocyError, error_response, grocy_error_handler
from grocy.core.routing import is_legacy_api
from grocy.lifespan import lifespan
from grocy.mcp.http import create_mcp_http_app, mcp_http_routes


def create_app() -> FastAPI:
    settings = get_settings()
    mcp_app = create_mcp_http_app() if settings.mcp_enabled else None
    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        lifespan=combine_lifespans(lifespan, mcp_app.lifespan) if mcp_app else lifespan,
    )
    add_middleware(app, settings)
    app.add_exception_handler(GrocyError, grocy_error_handler)

    app.add_exception_handler(HTTPException, legacy_http_error)

    @app.exception_handler(DBAPIError)
    async def database_failure(request, error):
        if is_legacy_api(request.url.path):
            return await grocy_error_handler(request, php_error(database_error(error).message))
        raise error

    @app.exception_handler(IntegrityError)
    async def integrity_error_handler(_request, _exc):
        return error_response(
            GrocyError(
                "A required value, unique value, or reference is invalid",
                status_code=409,
                code="constraint_conflict",
            )
        )

    app.include_router(compatibility_router)
    app.include_router(v2_router)
    if mcp_app is not None:
        # After the v2 router, so the custom /api/v2/mcp/call and /tools routes keep priority.
        app.router.routes.extend(mcp_http_routes(mcp_app))
    return app


app = create_app()


def run() -> None:
    import uvicorn

    settings = get_settings()
    uvicorn.run(
        "grocy.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
    )
