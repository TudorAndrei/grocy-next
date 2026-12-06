"""Label-photo and reference evidence attached to a product's nutrition record."""

from __future__ import annotations

import io
import re
import uuid
from collections.abc import Iterable
from functools import partial
from pathlib import Path

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from grocy.core.actor import Actor
from grocy.core.errors import GrocyError, NotFoundError
from grocy.db.models.nutrition import (
    NutritionEvidence,
    NutritionProposal,
    NutritionRevision,
    ProductNutrition,
)
from grocy.db.transaction_effects import on_commit, on_rollback
from grocy.domains.files.storage import NUTRITION_GROUP, group_directory
from grocy.domains.nutrition.schemas import (
    NutritionEvidenceView,
    NutritionProposeRequest,
    NutritionSource,
    SourceType,
)

_IMAGE_EXTENSIONS = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "GIF": ".gif"}
_STORED_NAME = re.compile(r"^[A-Za-z0-9_-]+\.[A-Za-z0-9]+$")


def evidence_directory() -> Path:
    return group_directory(NUTRITION_GROUP)


def stored_file_path(photo_path: str | None) -> Path | None:
    """Resolve a `nutrition/<name>` reference to a file below the nutrition group."""
    if not photo_path:
        return None
    group, _, name = photo_path.partition("/")
    if group != NUTRITION_GROUP or _STORED_NAME.fullmatch(name) is None:
        return None
    directory = evidence_directory().resolve()
    path = (directory / name).resolve()
    return path if path.parent == directory else None


def _detect_extension(data: bytes) -> str:
    from PIL import Image, UnidentifiedImageError

    try:
        with Image.open(io.BytesIO(data)) as image:
            image.verify()
            extension = _IMAGE_EXTENSIONS.get(image.format or "")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise GrocyError(
            "Evidence file is not a valid image", status_code=422, code="invalid_image"
        ) from error
    if extension is None:
        raise GrocyError(
            "Evidence image must be JPEG, PNG, WebP, or GIF",
            status_code=422,
            code="unsupported_image",
        )
    return extension


def _write_file(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


async def delete_unreferenced_files(
    session: AsyncSession, photo_paths: Iterable[str | None]
) -> None:
    """Delete stored files that no evidence row names, after the transaction commits."""
    for photo_path in {photo_path for photo_path in photo_paths if photo_path}:
        path = stored_file_path(photo_path)
        if path is None:
            continue
        shared = await session.scalar(
            select(NutritionEvidence.id).where(NutritionEvidence.photo_path == photo_path).limit(1)
        )
        if shared is None:
            on_commit(session, partial(path.unlink, missing_ok=True))


class EvidenceService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    def _view(self, row: NutritionEvidence, nutrition: ProductNutrition) -> NutritionEvidenceView:
        return NutritionEvidenceView(
            id=row.id,
            product_id=nutrition.product_id,
            revision=row.revision,
            current_revision=bool(nutrition.is_current),
            source_type=row.source_type,
            photo_path=row.photo_path,
            external_url=row.external_url,
            file_url=None,
            barcode=row.barcode,
            notes=row.notes,
            contributor_id=row.contributor_id,
            created_at=row.created_at,
        )

    async def _current_row(
        self, product_id: int, barcode: str | None = None
    ) -> ProductNutrition | None:
        stmt = select(ProductNutrition).where(
            ProductNutrition.product_id == product_id,
            ProductNutrition.is_current == 1,
        )
        stmt = stmt.where(
            ProductNutrition.barcode.is_(None)
            if barcode is None
            else ProductNutrition.barcode == barcode
        )
        rows = (await self.session.execute(stmt.order_by(ProductNutrition.id.desc()))).scalars()
        row = rows.first()
        if row is None and barcode is not None:
            return await self._current_row(product_id)
        return row

    async def list_for_product(self, product_id: int) -> list[NutritionEvidenceView]:
        from grocy.db.models.catalog import Product

        if await self.session.get(Product, product_id) is None:
            raise NotFoundError(f"Product {product_id} not found")
        stmt = (
            select(NutritionEvidence, ProductNutrition)
            .join(ProductNutrition, ProductNutrition.id == NutritionEvidence.nutrition_id)
            .where(ProductNutrition.product_id == product_id)
            .order_by(NutritionEvidence.id.desc())
        )
        result = await self.session.execute(stmt)
        return [self._view(evidence, nutrition) for evidence, nutrition in result.all()]

    async def list_for_proposal(self, proposal_id: int) -> list[NutritionSource]:
        row = await self.session.get(NutritionProposal, proposal_id)
        if row is None:
            raise NotFoundError(f"Proposal {proposal_id} not found")
        source = NutritionProposeRequest.model_validate_json(row.payload_json).source
        return [source] if source.photo_path or source.external_url else []

    async def attach(
        self,
        actor: Actor,
        product_id: int,
        *,
        source_type: str,
        photo_path: str | None = None,
        external_url: str | None = None,
        barcode: str | None = None,
        notes: str | None = None,
    ) -> NutritionEvidenceView | None:
        """Attach evidence to the current nutrition revision; None means no record exists."""
        row = await self._current_row(product_id, barcode)
        if row is None:
            return None
        evidence = NutritionEvidence(
            nutrition_id=row.id,
            revision=row.revision,
            source_type=source_type,
            photo_path=photo_path,
            external_url=external_url,
            barcode=barcode,
            notes=notes,
            contributor_id=actor.user_id,
        )
        self.session.add(evidence)
        await self.session.flush()
        await self.session.refresh(evidence)
        return self._view(evidence, row)

    async def attach_reference(
        self,
        actor: Actor,
        product_id: int,
        *,
        source_type: str = SourceType.PACKAGING_LABEL.value,
        photo_path: str | None = None,
        external_url: str | None = None,
        barcode: str | None = None,
        notes: str | None = None,
    ) -> NutritionEvidenceView:
        """Attach a checked reference: an uploaded nutrition file or an http(s) address."""
        self._check_source_type(source_type)
        if not photo_path and not external_url:
            raise GrocyError(
                "Provide photo_path or external_url", status_code=422, code="invalid_evidence"
            )
        if photo_path:
            path = stored_file_path(photo_path)
            if path is None or not await run_in_threadpool(path.is_file):
                raise GrocyError(
                    "photo_path must name an uploaded file as nutrition/<file name>",
                    status_code=422,
                    code="invalid_evidence",
                )
        if external_url and not re.match(r"^https?://", external_url, re.IGNORECASE):
            raise GrocyError(
                "external_url must be an http or https address",
                status_code=422,
                code="invalid_evidence",
            )
        return await self._attach_or_fail(
            actor,
            product_id,
            source_type=source_type,
            photo_path=photo_path,
            external_url=external_url,
            barcode=barcode,
            notes=notes,
        )

    async def attach_upload(
        self,
        actor: Actor,
        product_id: int,
        data: bytes,
        *,
        source_type: str = SourceType.PACKAGING_LABEL.value,
        barcode: str | None = None,
        notes: str | None = None,
    ) -> NutritionEvidenceView:
        self._check_source_type(source_type)
        if not data:
            raise GrocyError("Evidence file is empty", status_code=422, code="invalid_image")
        if await self._current_row(product_id, barcode) is None:
            raise NotFoundError(f"No nutrition record for product {product_id}")
        extension = await run_in_threadpool(_detect_extension, data)
        name = f"{uuid.uuid4().hex}{extension}"
        path = evidence_directory() / name
        on_rollback(self.session, partial(path.unlink, missing_ok=True))
        await run_in_threadpool(_write_file, path, data)
        return await self._attach_or_fail(
            actor,
            product_id,
            source_type=source_type,
            photo_path=f"{NUTRITION_GROUP}/{name}",
            barcode=barcode,
            notes=notes,
        )

    async def _attach_or_fail(
        self,
        actor: Actor,
        product_id: int,
        **values: str | None,
    ) -> NutritionEvidenceView:
        view = await self.attach(
            actor,
            product_id,
            source_type=values.pop("source_type") or SourceType.PACKAGING_LABEL.value,
            **values,
        )
        if view is None:
            from grocy.db.models.catalog import Product

            if await self.session.get(Product, product_id) is None:
                raise NotFoundError(f"Product {product_id} not found")
            raise NotFoundError(f"No nutrition record for product {product_id}")
        return view

    @staticmethod
    def _check_source_type(source_type: str) -> None:
        try:
            SourceType(source_type)
        except ValueError as error:
            raise GrocyError(
                f"Unknown source type '{source_type}'", status_code=422, code="invalid_evidence"
            ) from error

    async def _owned(
        self, product_id: int, evidence_id: int
    ) -> tuple[NutritionEvidence, ProductNutrition]:
        stmt = (
            select(NutritionEvidence, ProductNutrition)
            .join(ProductNutrition, ProductNutrition.id == NutritionEvidence.nutrition_id)
            .where(NutritionEvidence.id == evidence_id, ProductNutrition.product_id == product_id)
        )
        found = (await self.session.execute(stmt)).first()
        if found is None:
            raise NotFoundError(f"Evidence {evidence_id} not found for product {product_id}")
        return found[0], found[1]

    async def get(self, product_id: int, evidence_id: int) -> NutritionEvidenceView:
        evidence, nutrition = await self._owned(product_id, evidence_id)
        return self._view(evidence, nutrition)

    async def file_for(self, product_id: int, evidence_id: int) -> Path:
        evidence, _ = await self._owned(product_id, evidence_id)
        path = stored_file_path(evidence.photo_path)
        if path is None or not await run_in_threadpool(path.is_file):
            raise NotFoundError(f"Evidence {evidence_id} has no stored file")
        return path

    async def delete(self, product_id: int, evidence_id: int) -> None:
        evidence, _ = await self._owned(product_id, evidence_id)
        photo_path = evidence.photo_path
        await self.session.execute(
            update(NutritionRevision)
            .where(NutritionRevision.evidence_id == evidence_id)
            .values(evidence_id=None)
        )
        await self.session.execute(
            delete(NutritionEvidence).where(NutritionEvidence.id == evidence_id)
        )
        await self.session.flush()
        await delete_unreferenced_files(self.session, [photo_path])
