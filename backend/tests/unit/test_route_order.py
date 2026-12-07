"""The router tries routes in registration order, so an earlier route can hide a later one."""

import re

from fastapi.routing import iter_route_contexts
from starlette.routing import Match

from grocy.main import create_app


def test_no_route_is_hidden_by_an_earlier_route():
    routes = list(iter_route_contexts(create_app().router.routes))
    hidden = []
    for index, route in enumerate(routes):
        if route.methods is None or route.path is None:
            continue
        path = re.sub(r"\{[^}]+\}", "1", route.path)
        for method in sorted(route.methods):
            scope = {"type": "http", "path": path, "method": method}
            earlier = next((r for r in routes[:index] if r.matches(scope)[0] is Match.FULL), None)
            if earlier is not None:
                hidden.append(f"{method} {route.path} is answered by {earlier.path}")
    assert hidden == []
