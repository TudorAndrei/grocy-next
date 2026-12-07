"""Pass a JSON body through Grocy's request filter before FastAPI validates it."""

import json
from collections.abc import Callable, Coroutine
from contextlib import aclosing
from datetime import date, datetime
from decimal import Decimal
from typing import Any, get_args, get_origin

from fastapi import Request, Response
from fastapi.routing import APIRoute
from pydantic import BaseModel, model_validator

from grocy.api.auth import RoutePermission
from grocy.api.session import get_db_session
from grocy.compatibility.php import has_json_content_type, parse_request_body
from grocy.core.errors import GrocyError
from grocy.core.request_context import bound


class FilteredBody(BaseModel):
    """A body whose optional fields read Grocy's empty string as their default."""

    @model_validator(mode="before")
    @classmethod
    def optional_empty_values(cls, values: Any) -> Any:
        if not isinstance(values, dict):
            return values
        values = dict(values)
        for name, field in cls.model_fields.items():
            if values.get(name) != "" or field.is_required():
                continue
            kinds = get_args(field.annotation) or (field.annotation,)
            if any(
                kind in {bool, int, Decimal, date, datetime} or get_origin(kind) is list
                for kind in kinds
            ):
                values[name] = field.get_default(call_default_factory=True)
        return values


class _FilteredRequest(Request):
    def __init__(self, original: Request, body: bytes) -> None:
        super().__init__(original.scope, original.receive)
        self._filtered_body = body

    async def body(self) -> bytes:
        return self._filtered_body


class FilteredBodyRoute(APIRoute):
    """Check the actor and the Content-Type first, like Grocy; an unreadable body is empty."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        original = super().get_route_handler()
        if self.body_field is None:
            return original
        gate = next(
            dependency.call
            for dependency in self.dependant.dependencies
            if isinstance(dependency.call, RoutePermission)
        )

        async def handle(request: Request) -> Response:
            async with aclosing(get_db_session(request)) as sessions:
                session = await anext(sessions)
                actor = await gate(request, session)
                with bound(request, session, actor):
                    if not has_json_content_type(request):
                        raise GrocyError("Bad Content-Type")
                    body = parse_request_body(await request.body()) or {}
                    filtered = json.dumps(body, ensure_ascii=False).encode()
                    return await original(_FilteredRequest(request, filtered))

        return handle
