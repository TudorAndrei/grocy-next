"""The web application's API under /api/v2, one router per feature area."""

from fastapi import APIRouter

from grocy.api.v2 import (
    access,
    calendar,
    codes,
    content,
    custom_data,
    files,
    household,
    mcp,
    mealplan,
    nutrition,
    products,
    recipes,
    settings,
    setup,
    shopping,
    stock,
    system,
)

router = APIRouter(prefix="/api/v2")
for area in (
    nutrition,
    shopping,
    mcp,
    access,
    mealplan,
    files,
    household,
    settings,
    setup,
    calendar,
    codes,
    content,
    custom_data,
    recipes,
    products,
    stock,
    system,
):
    router.include_router(area.router)
