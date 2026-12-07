"""Which GET routes a short-lived download link may open: the routes marked downloadable.

A marked route also states the permission that an actor needs to create a link to it.
"""

from dataclasses import dataclass

from fastapi import Depends, params
from fastapi.routing import APIRoute, iter_route_contexts
from starlette.applications import Starlette
from starlette.routing import Match


@dataclass(frozen=True)
class _Downloadable:
    queries: frozenset[str]
    link_permission: str

    async def __call__(self) -> None:
        return None


def downloadable(*queries: str, link_permission: str) -> params.Depends:
    """Mark a GET route for download links, with the exact query strings it accepts."""
    return Depends(_Downloadable(frozenset({"", *queries}), link_permission))


def link_permission(app: Starlette, path_and_query: str) -> str | None:
    """The permission to link to the route that answers this GET; None if it has no link."""
    path, _, query = path_and_query.partition("?")
    if ".." in path.split("/"):
        return None
    scope = {"type": "http", "method": "GET", "path": path}
    for route in iter_route_contexts(app.router.routes):
        if route.matches(scope)[0] is not Match.FULL:
            continue
        original = route.original_route
        markers = (
            [d.dependency for d in original.dependencies] if isinstance(original, APIRoute) else []
        )
        return next(
            (
                m.link_permission
                for m in markers
                if isinstance(m, _Downloadable) and query in m.queries
            ),
            None,
        )
    return None
