from __future__ import annotations

import inspect
from contextlib import asynccontextmanager
from functools import lru_cache
from typing import Any, get_type_hints

from fastapi import Request
from pydantic import ConfigDict, ValidationError, create_model

from grocy.api.auth import authenticate_request
from grocy.core.actor import Actor
from grocy.core.auth import authenticate_key
from grocy.core.config import get_settings
from grocy.core.errors import GrocyError, NotFoundError
from grocy.core.request_context import current_actor
from grocy.db.session import get_session_factory
from grocy.mcp import tools

TOOL_PERMISSIONS = {
    "products_search": "STOCK",
    "products_get": "STOCK",
    "inventory_list": "STOCK",
    "inventory_purchase": "STOCK_PURCHASE",
    "inventory_consume": "STOCK_CONSUME",
    "inventory_transfer": "STOCK_TRANSFER",
    "inventory_open": "STOCK_OPEN",
    "inventory_set_amount": "STOCK_INVENTORY",
    "stock_undo": "STOCK_EDIT",
    "chores_list": "CHORES",
    "chore_execute": "CHORE_TRACK_EXECUTION",
    "tasks_list": "TASKS",
    "task_complete": "TASKS_MARK_COMPLETED",
    "batteries_list": "BATTERIES",
    "battery_charge": "BATTERIES_TRACK_CHARGE_CYCLE",
    "meal_plan_get": "RECIPES_MEALPLAN",
    "meal_plan_add": "RECIPES_MEALPLAN",
    "meal_plan_nutrition_totals": "RECIPES_MEALPLAN",
    "shopping_lists_list": "SHOPPINGLIST",
    "shopping_list_get": "SHOPPINGLIST",
    "shopping_list_add": "SHOPPINGLIST_ITEMS_ADD",
    "recipes_search": "RECIPES",
    "recipe_consume": "STOCK_CONSUME",
    "recipe_fulfillment": "RECIPES",
    "recipe_nutrition_totals": "RECIPES",
    "nutrition_get": "STOCK",
    "nutrition_propose_update": "STOCK",
    "nutrition_proposals_list": "STOCK",
    "nutrition_proposal_reject": "MASTER_DATA_EDIT",
    "nutrition_commit_update": "MASTER_DATA_EDIT",
    "nutrition_upsert": "MASTER_DATA_EDIT",
    "nutrition_attach_evidence": "STOCK",
}
TOOL_CATALOG = list(TOOL_PERMISSIONS)
WRITE_TOOLS = frozenset(
    {
        "inventory_purchase",
        "inventory_consume",
        "inventory_transfer",
        "inventory_open",
        "inventory_set_amount",
        "stock_undo",
        "chore_execute",
        "task_complete",
        "battery_charge",
        "meal_plan_add",
        "shopping_list_add",
        "recipe_consume",
        "nutrition_propose_update",
        "nutrition_proposal_reject",
        "nutrition_commit_update",
        "nutrition_upsert",
        "nutrition_attach_evidence",
    }
)


@lru_cache
def _arguments_model(name: str):
    fn = getattr(tools, name)
    hints = get_type_hints(fn)
    fields: dict[str, Any] = {
        p.name: (hints[p.name], ... if p.default is inspect.Parameter.empty else p.default)
        for p in inspect.signature(fn).parameters.values()
        if p.name not in {"session", "actor"}
    }
    return create_model(f"{name}Arguments", __config__=ConfigDict(extra="forbid"), **fields)


async def dispatch(session, actor: Actor, name: str, arguments: dict[str, Any]) -> Any:
    if not get_settings().mcp_enabled:
        raise GrocyError("MCP is disabled", status_code=503)
    if name not in TOOL_PERMISSIONS:
        raise NotFoundError(f"Unknown MCP tool '{name}'")
    actor.require(TOOL_PERMISSIONS[name])
    try:
        args = _arguments_model(name).model_validate(arguments).model_dump()
    except ValidationError as exc:
        raise GrocyError(str(exc), status_code=422, code="invalid_arguments") from exc
    fn = getattr(tools, name)
    if "actor" in inspect.signature(fn).parameters:
        args["actor"] = actor
    try:
        if (
            name in WRITE_TOOLS
            and get_settings().active_database_url().startswith("sqlite")
            and not session.info.get("write_lock")
        ):
            from sqlalchemy import text

            await session.execute(text("BEGIN IMMEDIATE"))
        return await fn(session, **args)
    except (ValueError, TypeError) as exc:
        raise GrocyError(str(exc), status_code=422, code="invalid_arguments") from exc


def _request_key(request: Request) -> str | None:
    """The key from the API key header, or else from an Authorization bearer token."""
    if key := request.headers.get(get_settings().api_key_header):
        return key
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    return token.strip() or None if scheme.lower() == "bearer" else None


async def authenticate_http(request: Request, session) -> Actor:
    """Resolve the calling actor of one MCP HTTP request, like any other v2 request."""
    return await authenticate_request(request, session, _request_key(request))


def create_mcp_server(*, http: bool = False):
    """Build the MCP server.

    The stdio server runs the application lifespan itself and acts as the configured MCP
    key. The `http` server is mounted in the application, so it shares the application
    lifespan and acts as the user of each request's own API key.
    """
    from fastmcp import FastMCP
    from fastmcp.server.dependencies import get_http_request

    @asynccontextmanager
    async def mcp_lifespan(_server):
        from grocy.main import lifespan

        async with lifespan(None):
            yield {}

    mcp = FastMCP("grocy-next") if http else FastMCP("grocy-next", lifespan=mcp_lifespan)

    async def resolve_actor(session) -> Actor:
        try:
            request = get_http_request()
        except RuntimeError:
            if http:
                raise GrocyError("Missing HTTP request", status_code=401) from None
            settings = get_settings()
            return await authenticate_key(
                session, settings.mcp_api_key or settings.dev_open_api_key
            )
        if actor := current_actor(request):
            session.info["actor_user_id"] = actor.user_id
            return actor
        return await authenticate_http(request, session)

    def register(name: str) -> None:
        fn = getattr(tools, name)
        hints = get_type_hints(fn)
        parameters = [
            p.replace(annotation=hints[p.name])
            for p in inspect.signature(fn).parameters.values()
            if p.name not in {"session", "actor"}
        ]
        signature = inspect.Signature(parameters, return_annotation=hints.get("return", Any))

        async def invoke(*args, **kwargs):
            bound = signature.bind(*args, **kwargs)
            bound.apply_defaults()
            async with get_session_factory()() as session:
                actor = await resolve_actor(session)
                return await dispatch(session, actor, name, dict(bound.arguments))

        invoke.__name__ = name
        invoke.__doc__ = fn.__doc__ or name.replace("_", " ").capitalize() + "."
        invoke.__annotations__ = {p.name: p.annotation for p in parameters}
        invoke.__annotations__["return"] = signature.return_annotation
        invoke.__dict__["__signature__"] = signature
        mcp.tool(invoke)

    for name in TOOL_CATALOG:
        register(name)
    return mcp
