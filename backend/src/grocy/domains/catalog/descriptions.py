"""Stored descriptions of products, recipes and equipment, rendered as safe HTML."""

from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from grocy.compatibility.sanitizer import render_html
from grocy.core.errors import NotFoundError
from grocy.db.models.catalog import Product
from grocy.db.models.equipment import Equipment
from grocy.db.models.recipes import Recipe
from grocy.domains.content_editor import editor_document

ContentEntity = Literal["products", "recipes", "equipment"]

_MODELS: dict[ContentEntity, type[Product] | type[Recipe] | type[Equipment]] = {
    "products": Product,
    "recipes": Recipe,
    "equipment": Equipment,
}
_EDITOR_LABELS: dict[ContentEntity, str] = {
    "products": "Description",
    "recipes": "Preparation",
    "equipment": "Notes",
}


async def rendered_descriptions(
    session: AsyncSession, entity: ContentEntity
) -> list[tuple[int, str]]:
    model = _MODELS[entity]
    rows = (await session.execute(select(model.id, model.description))).all()
    return await run_in_threadpool(
        lambda: [(identity, render_html(html or "")) for identity, html in rows]
    )


async def rendered_description(session: AsyncSession, entity: ContentEntity, object_id: int) -> str:
    row = await session.get(_MODELS[entity], object_id)
    if row is None:
        raise NotFoundError("Record not found")
    return render_html(row.description or "")


async def description_editor(entity: ContentEntity, html: str, locale: str, *, paste: bool) -> str:
    return await run_in_threadpool(
        editor_document,
        html,
        locale,
        label=_EDITOR_LABELS[entity],
        channel="grocy-description",
        paste_initial=paste,
    )
