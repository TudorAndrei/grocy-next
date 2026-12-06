"""HTTP responses for code images and paper labels, shared by the native and v2 routes."""

from fastapi import Request, Response
from fastapi.responses import HTMLResponse
from sqlalchemy.ext.asyncio import AsyncSession

from grocy.domains.printing.codes import code_image
from grocy.domains.printing.paper import stock_entry_paper
from grocy.domains.stock.entries import stock_entry_row


async def code_response(request: Request, code: str) -> Response:
    image = await code_image(code, request.scope["query_string"])
    return Response(image.data, headers=image.headers, media_type=image.media_type)


async def entry_paper_response(
    request: Request, session: AsyncSession, entry_id: str, user_id: int
) -> HTMLResponse:
    entry = await stock_entry_row(session, entry_id)
    base_url = str(request.base_url).rstrip("/")
    accept_language = request.headers.get("accept-language", "")
    return HTMLResponse(await stock_entry_paper(session, entry, user_id, accept_language, base_url))
