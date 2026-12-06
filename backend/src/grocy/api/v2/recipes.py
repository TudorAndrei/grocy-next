from fastapi import APIRouter, Request, Response

from grocy.api.auth import AuthenticatedActor
from grocy.api.printing import code_response
from grocy.api.session import DbSession
from grocy.domains.codes import grocycode
from grocy.domains.recipes.presentation import (
    RecipeListItem,
    RecipeView,
    recipe_overview,
    recipe_view,
)

router = APIRouter(tags=["recipes"])


@router.get("/recipes/{recipe_id}/grocycode")
async def get_recipe_code(recipe_id: str, request: Request, _actor: AuthenticatedActor) -> Response:
    return await code_response(request, grocycode.encode(grocycode.RECIPE, recipe_id))


@router.get("/recipes/overview")
async def get_recipe_overview(
    _actor: AuthenticatedActor, session: DbSession
) -> list[RecipeListItem]:
    return await recipe_overview(session)


@router.get("/recipes/{recipe_id}/view")
async def get_recipe_view(
    recipe_id: int, _actor: AuthenticatedActor, session: DbSession
) -> RecipeView:
    return await recipe_view(session, recipe_id)
