from html import escape
from typing import Any

from fastapi import Request, Response
from fastapi.responses import HTMLResponse, JSONResponse

from grocy.core.request_context import api_path, is_legacy_page
from grocy.core.routing import is_legacy_api
from grocy.core.urls import construct_url, request_base


class GrocyError(Exception):
    def __init__(
        self,
        message: str,
        *,
        status_code: int = 400,
        code: str | None = "error",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.details = details


class NotFoundError(GrocyError):
    def __init__(self, message: str = "Not found", *, code: str | None = "not_found") -> None:
        super().__init__(message, status_code=404, code=code)


class UnauthorizedError(GrocyError):
    def __init__(self, message: str = "Unauthorized") -> None:
        super().__init__(message, status_code=401, code="unauthorized")


class ConflictError(GrocyError):
    def __init__(self, message: str = "Conflict") -> None:
        super().__init__(message, status_code=409, code="conflict")


async def grocy_error_handler(_request: Request, exc: Exception) -> Response:
    assert isinstance(exc, GrocyError)
    if is_legacy_page(_request):
        if isinstance(exc, UnauthorizedError):
            return Response(
                status_code=302,
                headers={
                    "Location": construct_url(request_base(_request), "/login"),
                    "Content-Type": "text/html; charset=UTF-8",
                },
            )
        if exc.details is not None:
            return HTMLResponse(
                '<!DOCTYPE html><html lang="en"><head><title>Request failed</title></head>'
                "<body><h1>Request failed</h1><p>" + escape(exc.message) + "</p></body></html>",
                status_code=exc.status_code if exc.status_code in {403, 404} else 500,
            )
    if isinstance(exc, UnauthorizedError) and is_legacy_api(api_path(_request)):
        return Response(status_code=401, headers={"Content-Type": "text/html; charset=UTF-8"})
    return error_response(exc)


def error_response(
    exc: GrocyError, *, status_code: int | None = None, headers: dict[str, str] | None = None
) -> JSONResponse:
    """The JSON error envelope of the v2 API."""
    content: dict[str, Any] = {"error_message": exc.message}
    if exc.code is not None:
        content["error_code"] = exc.code
    if exc.details is not None:
        content["error_details"] = exc.details
    return JSONResponse(
        status_code=exc.status_code if status_code is None else status_code,
        content=content,
        headers=headers,
    )
