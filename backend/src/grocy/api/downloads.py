"""Which GET routes a short-lived download link may open: the routes marked downloadable."""

from dataclasses import dataclass

from fastapi import Depends, params
from fastapi.routing import APIRoute, iter_route_contexts
from starlette.applications import Starlette
from starlette.routing import Match


@dataclass(frozen=True)
class _Downloadable:
    queries: frozenset[str]

    async def __call__(self) -> None:
        return None


def downloadable(*queries: str) -> params.Depends:
    """Mark a GET route for download links, with the exact query strings it accepts."""
    return Depends(_Downloadable(frozenset({"", *queries})))


def is_downloadable(app: Starlette, path_and_query: str) -> bool:
    """Whether the route that answers this GET is downloadable with this exact query."""
    path, _, query = path_and_query.partition("?")
    if ".." in path.split("/"):
        return False
    scope = {"type": "http", "method": "GET", "path": path}
    for route in iter_route_contexts(app.router.routes):
        if route.matches(scope)[0] is not Match.FULL:
            continue
        original = route.original_route
        markers = (
            [d.dependency for d in original.dependencies] if isinstance(original, APIRoute) else []
        )
        return any(isinstance(m, _Downloadable) and query in m.queries for m in markers)
    return False
