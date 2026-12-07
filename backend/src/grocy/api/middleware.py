"""The HTTP middleware stack and the order that it depends on."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from grocy.api.cors import GrocyCorsHeadersMiddleware
from grocy.api.legacy_http import LegacyHttpMiddleware
from grocy.api.native_protocol import NativeProtocol
from grocy.core.config import Settings


def add_middleware(app: FastAPI, settings: Settings) -> None:
    """Install the middleware, from the outermost layer to the innermost.

    1. NativeProtocol (native PHP mode) relays each legacy API request to PHP's HTTP
       runtime. It is outermost, so PHP's own responses reach the client unchanged.
    2. GrocyCorsHeadersMiddleware sets Grocy's CORS headers on API and file responses,
       including the OPTIONS responses of the legacy HTTP layer. For that reason it is
       outside LegacyHttpMiddleware, and it resolves the mounted path by itself.
    3. LegacyHttpMiddleware (Python mode) removes the configured mount and gives legacy
       paths Slim's method and slash rules.
    4. CORSMiddleware applies the configured origins, which the v2 API keeps.
    """
    # Starlette makes the last added middleware the outermost.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    if not settings.use_native_php:
        app.add_middleware(LegacyHttpMiddleware)
    app.add_middleware(GrocyCorsHeadersMiddleware)
    if settings.use_native_php:
        app.add_middleware(NativeProtocol)
