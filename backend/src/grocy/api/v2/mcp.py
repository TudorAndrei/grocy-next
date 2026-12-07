"""The REST form of MCP tool calls, under /api/v2/mcp."""

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from grocy.api.auth import AuthenticatedActor
from grocy.api.session import DbSession
from grocy.mcp.server import TOOL_CATALOG, dispatch

router = APIRouter(prefix="/mcp", tags=["mcp"])


class McpCallRequest(BaseModel):
    tool: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class McpTools(BaseModel):
    tools: list[str]


@router.get("/tools")
async def list_tools(_actor: AuthenticatedActor) -> McpTools:
    return McpTools(tools=TOOL_CATALOG)


# Each tool defines its own result, so the call response stays open-ended.
@router.post("/call")
async def call_tool(body: McpCallRequest, actor: AuthenticatedActor, session: DbSession) -> Any:
    return await dispatch(session, actor, body.tool, body.arguments)
