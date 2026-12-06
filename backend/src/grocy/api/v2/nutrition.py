import mimetypes
from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, File, Form, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse

from grocy.api.auth import allowed
from grocy.api.session import DbSession
from grocy.core.actor import Actor
from grocy.core.config import get_settings
from grocy.core.errors import GrocyError, NotFoundError
from grocy.domains.nutrition.evidence import EvidenceService, stored_file_path
from grocy.domains.nutrition.schemas import (
    NutritionEvidenceReference,
    NutritionEvidenceView,
    NutritionProposalView,
    NutritionProposeRequest,
    NutritionRecord,
    NutritionRevisionView,
    NutritionSource,
    NutritionUpsertRequest,
    ProposalStatus,
    SourceType,
)
from grocy.domains.nutrition.service import NutritionService
from grocy.domains.nutrition.totals import (
    MealPlanNutrition,
    NutritionTotalsService,
    RecipeNutrition,
)

router = APIRouter(tags=["nutrition"])


def _linked(request: Request, view: NutritionEvidenceView) -> NutritionEvidenceView:
    if stored_file_path(view.photo_path) is not None:
        view.file_url = request.app.url_path_for(
            "get_evidence_file", product_id=str(view.product_id), evidence_id=str(view.id)
        )
    return view


@router.get("/products/{product_id}/nutrition", response_model=NutritionRecord)
async def get_nutrition(
    product_id: int,
    _actor: Annotated[Actor, allowed("STOCK")],
    session: DbSession,
    barcode: Annotated[str | None, Query()] = None,
) -> NutritionRecord:
    nutrition = NutritionService(session)
    record = await nutrition.get(product_id, barcode=barcode)
    if record is None:
        raise NotFoundError(f"No nutrition record for product {product_id}")
    return record


@router.put("/products/{product_id}/nutrition", response_model=NutritionRecord)
async def upsert_nutrition(
    product_id: int,
    body: NutritionUpsertRequest,
    actor: Annotated[Actor, allowed("MASTER_DATA_EDIT")],
    session: DbSession,
) -> NutritionRecord:
    nutrition = NutritionService(session)
    result = await nutrition.upsert(actor, product_id, body)
    await session.commit()
    return result


@router.get(
    "/products/{product_id}/nutrition/revisions",
    response_model=list[NutritionRevisionView],
)
async def list_revisions(
    product_id: int,
    _actor: Annotated[Actor, allowed("STOCK")],
    session: DbSession,
) -> list[NutritionRevisionView]:
    nutrition = NutritionService(session)
    return await nutrition.revisions(product_id)


@router.post(
    "/products/{product_id}/nutrition/revisions/{revision}/restore",
    response_model=NutritionRecord,
)
async def restore_revision(
    product_id: int,
    revision: int,
    actor: Annotated[Actor, allowed("MASTER_DATA_EDIT")],
    session: DbSession,
) -> NutritionRecord:
    nutrition = NutritionService(session)
    result = await nutrition.restore(actor, product_id, revision)
    await session.commit()
    return result


@router.post("/nutrition/proposals", response_model=NutritionProposalView)
async def create_proposal(
    body: NutritionProposeRequest,
    actor: Annotated[Actor, allowed("STOCK")],
    session: DbSession,
) -> NutritionProposalView:
    nutrition = NutritionService(session)
    result = await nutrition.propose(actor, body)
    await session.commit()
    return result


@router.get("/nutrition/proposals", response_model=list[NutritionProposalView])
async def list_proposals(
    _actor: Annotated[Actor, allowed("STOCK")],
    session: DbSession,
    status: Annotated[ProposalStatus | None, Query()] = ProposalStatus.PENDING,
    product_id: Annotated[int | None, Query()] = None,
) -> list[NutritionProposalView]:
    nutrition = NutritionService(session)
    return await nutrition.list_proposals(status=status, product_id=product_id)


@router.post("/nutrition/proposals/{proposal_id}/approve", response_model=NutritionRecord)
async def approve_proposal(
    proposal_id: int,
    actor: Annotated[Actor, allowed("MASTER_DATA_EDIT")],
    session: DbSession,
) -> NutritionRecord:
    nutrition = NutritionService(session)
    result = await nutrition.commit(actor, proposal_id)
    await session.commit()
    return result


@router.post("/nutrition/proposals/{proposal_id}/reject", response_model=NutritionProposalView)
async def reject_proposal(
    proposal_id: int,
    actor: Annotated[Actor, allowed("MASTER_DATA_EDIT")],
    session: DbSession,
    reason: str | None = None,
) -> NutritionProposalView:
    nutrition = NutritionService(session)
    result = await nutrition.reject(actor, proposal_id, reason=reason)
    await session.commit()
    return result


@router.get(
    "/products/{product_id}/nutrition/evidence",
    response_model=list[NutritionEvidenceView],
)
async def list_evidence(
    product_id: int,
    request: Request,
    _actor: Annotated[Actor, allowed("STOCK")],
    session: DbSession,
) -> list[NutritionEvidenceView]:
    views = await EvidenceService(session).list_for_product(product_id)
    return [_linked(request, view) for view in views]


@router.post(
    "/products/{product_id}/nutrition/evidence",
    response_model=NutritionEvidenceView,
    status_code=201,
)
async def upload_evidence(
    product_id: int,
    request: Request,
    actor: Annotated[Actor, allowed("MASTER_DATA_EDIT")],
    session: DbSession,
    file: Annotated[UploadFile, File()],
    source_type: Annotated[SourceType, Form()] = SourceType.PACKAGING_LABEL,
    barcode: Annotated[str | None, Form()] = None,
    notes: Annotated[str | None, Form()] = None,
) -> NutritionEvidenceView:
    limit = get_settings().max_upload_bytes
    data = bytearray()
    while chunk := await file.read(1024 * 1024):
        data.extend(chunk)
        if len(data) > limit:
            raise GrocyError("File exceeds the upload limit", status_code=413)
    view = await EvidenceService(session).attach_upload(
        actor,
        product_id,
        bytes(data),
        source_type=source_type.value,
        barcode=barcode or None,
        notes=notes,
    )
    await session.commit()
    return _linked(request, view)


@router.post(
    "/products/{product_id}/nutrition/evidence/reference",
    response_model=NutritionEvidenceView,
    status_code=201,
)
async def attach_evidence_reference(
    product_id: int,
    body: NutritionEvidenceReference,
    request: Request,
    actor: Annotated[Actor, allowed("MASTER_DATA_EDIT")],
    session: DbSession,
) -> NutritionEvidenceView:
    view = await EvidenceService(session).attach_reference(
        actor,
        product_id,
        source_type=body.source_type.value,
        photo_path=body.photo_path,
        external_url=body.external_url,
        barcode=body.barcode,
        notes=body.notes,
    )
    await session.commit()
    return _linked(request, view)


@router.get(
    "/products/{product_id}/nutrition/evidence/{evidence_id}",
    response_model=NutritionEvidenceView,
)
async def get_evidence(
    product_id: int,
    evidence_id: int,
    request: Request,
    _actor: Annotated[Actor, allowed("STOCK")],
    session: DbSession,
) -> NutritionEvidenceView:
    return _linked(request, await EvidenceService(session).get(product_id, evidence_id))


@router.get("/products/{product_id}/nutrition/evidence/{evidence_id}/file")
async def get_evidence_file(
    product_id: int,
    evidence_id: int,
    _actor: Annotated[Actor, allowed("STOCK")],
    session: DbSession,
) -> FileResponse:
    path = await EvidenceService(session).file_for(product_id, evidence_id)
    return FileResponse(
        path,
        media_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream",
        content_disposition_type="inline",
        headers={"X-Content-Type-Options": "nosniff"},
    )


@router.delete("/products/{product_id}/nutrition/evidence/{evidence_id}", status_code=204)
async def delete_evidence(
    product_id: int,
    evidence_id: int,
    _actor: Annotated[Actor, allowed("MASTER_DATA_EDIT")],
    session: DbSession,
) -> Response:
    await EvidenceService(session).delete(product_id, evidence_id)
    await session.commit()
    return Response(status_code=204)


@router.get(
    "/nutrition/proposals/{proposal_id}/evidence",
    response_model=list[NutritionSource],
)
async def list_proposal_evidence(
    proposal_id: int, _actor: Annotated[Actor, allowed("STOCK")], session: DbSession
) -> list[NutritionSource]:
    return await EvidenceService(session).list_for_proposal(proposal_id)


@router.get("/recipes/{recipe_id}/nutrition", response_model=RecipeNutrition)
async def recipe_nutrition(
    recipe_id: int,
    actor: Annotated[Actor, allowed("STOCK", "RECIPES")],
    session: DbSession,
    servings: Annotated[Decimal | None, Query(gt=0)] = None,
) -> RecipeNutrition:
    return await NutritionTotalsService(session).recipe(recipe_id, servings)


@router.get("/meal-plan/nutrition", response_model=MealPlanNutrition)
async def meal_plan_nutrition(
    actor: Annotated[Actor, allowed("STOCK", "RECIPES_MEALPLAN")],
    session: DbSession,
    start: Annotated[date, Query()],
    end: Annotated[date, Query()],
) -> MealPlanNutrition:
    return await NutritionTotalsService(session).meal_plan(start, end)
