import mimetypes
from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, File, Form, Query, Response, UploadFile
from fastapi.responses import FileResponse

from grocy.core.auth import CurrentActor
from grocy.core.config import get_settings
from grocy.core.deps import DbSession, NutritionSvc
from grocy.core.errors import GrocyError, NotFoundError
from grocy.domains.nutrition.evidence import EvidenceService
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
from grocy.domains.nutrition.totals import (
    MealPlanNutrition,
    NutritionTotalsService,
    RecipeNutrition,
)

router = APIRouter(tags=["nutrition"])


@router.get("/products/{product_id}/nutrition", response_model=NutritionRecord)
async def get_nutrition(
    product_id: int,
    _actor: CurrentActor,
    nutrition: NutritionSvc,
    barcode: Annotated[str | None, Query()] = None,
) -> NutritionRecord:
    record = await nutrition.get(product_id, barcode=barcode)
    if record is None:
        raise NotFoundError(f"No nutrition record for product {product_id}")
    return record


@router.put("/products/{product_id}/nutrition", response_model=NutritionRecord)
async def upsert_nutrition(
    product_id: int,
    body: NutritionUpsertRequest,
    actor: CurrentActor,
    nutrition: NutritionSvc,
) -> NutritionRecord:
    return await nutrition.upsert(actor, product_id, body)


@router.get(
    "/products/{product_id}/nutrition/revisions",
    response_model=list[NutritionRevisionView],
)
async def list_revisions(
    product_id: int,
    _actor: CurrentActor,
    nutrition: NutritionSvc,
) -> list[NutritionRevisionView]:
    return await nutrition.revisions(product_id)


@router.post(
    "/products/{product_id}/nutrition/revisions/{revision}/restore",
    response_model=NutritionRecord,
)
async def restore_revision(
    product_id: int,
    revision: int,
    actor: CurrentActor,
    nutrition: NutritionSvc,
) -> NutritionRecord:
    return await nutrition.restore(actor, product_id, revision)


@router.post("/nutrition/proposals", response_model=NutritionProposalView)
async def create_proposal(
    body: NutritionProposeRequest,
    actor: CurrentActor,
    nutrition: NutritionSvc,
) -> NutritionProposalView:
    return await nutrition.propose(actor, body)


@router.get("/nutrition/proposals", response_model=list[NutritionProposalView])
async def list_proposals(
    _actor: CurrentActor,
    nutrition: NutritionSvc,
    status: Annotated[ProposalStatus | None, Query()] = ProposalStatus.PENDING,
    product_id: Annotated[int | None, Query()] = None,
) -> list[NutritionProposalView]:
    return await nutrition.list_proposals(status=status, product_id=product_id)


@router.post("/nutrition/proposals/{proposal_id}/approve", response_model=NutritionRecord)
async def approve_proposal(
    proposal_id: int,
    actor: CurrentActor,
    nutrition: NutritionSvc,
) -> NutritionRecord:
    return await nutrition.commit(actor, proposal_id)


@router.post("/nutrition/proposals/{proposal_id}/reject", response_model=NutritionProposalView)
async def reject_proposal(
    proposal_id: int,
    actor: CurrentActor,
    nutrition: NutritionSvc,
    reason: str | None = None,
) -> NutritionProposalView:
    return await nutrition.reject(actor, proposal_id, reason=reason)


@router.get(
    "/products/{product_id}/nutrition/evidence",
    response_model=list[NutritionEvidenceView],
)
async def list_evidence(
    product_id: int, _actor: CurrentActor, session: DbSession
) -> list[NutritionEvidenceView]:
    return await EvidenceService(session).list_for_product(product_id)


@router.post(
    "/products/{product_id}/nutrition/evidence",
    response_model=NutritionEvidenceView,
    status_code=201,
)
async def upload_evidence(
    product_id: int,
    actor: CurrentActor,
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
    return await EvidenceService(session).attach_upload(
        actor,
        product_id,
        bytes(data),
        source_type=source_type.value,
        barcode=barcode or None,
        notes=notes,
    )


@router.post(
    "/products/{product_id}/nutrition/evidence/reference",
    response_model=NutritionEvidenceView,
    status_code=201,
)
async def attach_evidence_reference(
    product_id: int,
    body: NutritionEvidenceReference,
    actor: CurrentActor,
    session: DbSession,
) -> NutritionEvidenceView:
    return await EvidenceService(session).attach_reference(
        actor,
        product_id,
        source_type=body.source_type.value,
        photo_path=body.photo_path,
        external_url=body.external_url,
        barcode=body.barcode,
        notes=body.notes,
    )


@router.get(
    "/products/{product_id}/nutrition/evidence/{evidence_id}",
    response_model=NutritionEvidenceView,
)
async def get_evidence(
    product_id: int, evidence_id: int, _actor: CurrentActor, session: DbSession
) -> NutritionEvidenceView:
    return await EvidenceService(session).get(product_id, evidence_id)


@router.get("/products/{product_id}/nutrition/evidence/{evidence_id}/file")
async def get_evidence_file(
    product_id: int, evidence_id: int, _actor: CurrentActor, session: DbSession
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
    product_id: int, evidence_id: int, _actor: CurrentActor, session: DbSession
) -> Response:
    await EvidenceService(session).delete(product_id, evidence_id)
    return Response(status_code=204)


@router.get(
    "/nutrition/proposals/{proposal_id}/evidence",
    response_model=list[NutritionSource],
)
async def list_proposal_evidence(
    proposal_id: int, _actor: CurrentActor, session: DbSession
) -> list[NutritionSource]:
    return await EvidenceService(session).list_for_proposal(proposal_id)


@router.get("/recipes/{recipe_id}/nutrition", response_model=RecipeNutrition)
async def recipe_nutrition(
    recipe_id: int,
    actor: CurrentActor,
    session: DbSession,
    servings: Annotated[Decimal | None, Query(gt=0)] = None,
) -> RecipeNutrition:
    actor.require("RECIPES")
    return await NutritionTotalsService(session).recipe(recipe_id, servings)


@router.get("/meal-plan/nutrition", response_model=MealPlanNutrition)
async def meal_plan_nutrition(
    actor: CurrentActor,
    session: DbSession,
    start: Annotated[date, Query()],
    end: Annotated[date, Query()],
) -> MealPlanNutrition:
    actor.require("RECIPES_MEALPLAN")
    return await NutritionTotalsService(session).meal_plan(start, end)
