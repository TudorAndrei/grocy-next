from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel

from grocy.api.v2.schemas import (
    FieldDefinition,
    IdName,
    LocationChoice,
    ProductBarcodes,
    ProductChoice,
    QuantityUnit,
    Row,
    UnitConversion,
)
from grocy.core.auth import AuthenticatedActor
from grocy.core.deps import DbSession
from grocy.domains.stock.booking_editor import booking_editor
from grocy.domains.stock.consume import consume_editor
from grocy.domains.stock.entries import EntriesView, entries_view, entry_editor
from grocy.domains.stock.journal import (
    JournalSummaryView,
    JournalView,
    journal_summary,
    journal_view,
)
from grocy.domains.stock.location_sheet import LocationSheetView, location_sheet_view
from grocy.domains.stock.overview import OverviewView, overview_view
from grocy.domains.stock.spendings import SpendingsView, spendings_view
from grocy.domains.stock.transfer import transfer_editor
from grocy.domains.system.service import SystemService

router = APIRouter(tags=["stock"])


class BookingEditor(BaseModel):
    barcode_lookup_plugin_name: str
    products: list[ProductChoice]
    locations: list[LocationChoice]
    stores: list[IdName]
    units: list[QuantityUnit]
    barcodes: list[ProductBarcodes]
    conversions: list[UnitConversion]
    fields: list[FieldDefinition]


class ConsumeEditor(BaseModel):
    barcode_lookup_plugin_name: str
    products: list[ProductChoice]
    locations: list[LocationChoice]
    units: list[QuantityUnit]
    barcodes: list[ProductBarcodes]
    conversions: list[UnitConversion]
    recipes: list[IdName]


class TransferEditor(BaseModel):
    barcode_lookup_plugin_name: str
    products: list[ProductChoice]
    locations: list[LocationChoice]
    units: list[QuantityUnit]
    barcodes: list[ProductBarcodes]
    conversions: list[UnitConversion]


class StockEntryRecord(Row):
    """A `stock` row with the product and stock unit names."""

    id: int
    stock_id: str
    product_id: int
    product_name: str
    qu_name: str | None


class StockEntryEditor(BaseModel):
    entry: StockEntryRecord
    locations: list[IdName]
    stores: list[IdName]
    fields: list[FieldDefinition]
    # Values of user-defined fields, keyed by field name.
    values: dict[str, Any]


@router.get("/stock/overview")
async def get_overview(
    request: Request, actor: AuthenticatedActor, session: DbSession
) -> OverviewView:
    locale = await SystemService(session).locale(
        actor.user_id, ",".join(request.headers.getlist("accept-language"))
    )
    return await overview_view(session, actor.user_id, locale)


@router.get("/stock/location-content-sheet")
async def get_location_content_sheet(
    request: Request,
    actor: AuthenticatedActor,
    session: DbSession,
    include_out_of_stock: str | None = None,
) -> LocationSheetView:
    locale = await SystemService(session).locale(
        actor.user_id, ",".join(request.headers.getlist("accept-language"))
    )
    return await location_sheet_view(session, include_out_of_stock is not None, locale)


@router.get("/stock/reports/spendings")
async def get_spendings(
    actor: AuthenticatedActor,
    session: DbSession,
    start_date: str | None = None,
    end_date: str | None = None,
    group_by: str | None = None,
    product_group: str | None = None,
) -> SpendingsView:
    return await spendings_view(session, start_date, end_date, group_by, product_group)


@router.get("/stock/consume/editor")
async def get_consume_editor(actor: AuthenticatedActor, session: DbSession) -> ConsumeEditor:
    return ConsumeEditor.model_validate(await consume_editor(session))


@router.get("/stock/purchase/editor")
async def get_purchase_editor(actor: AuthenticatedActor, session: DbSession) -> BookingEditor:
    return BookingEditor.model_validate(await booking_editor(session, include_inactive_units=False))


@router.get("/stock/inventory/editor")
async def get_inventory_editor(actor: AuthenticatedActor, session: DbSession) -> BookingEditor:
    return BookingEditor.model_validate(await booking_editor(session, include_inactive_units=True))


@router.get("/stock/transfer/editor")
async def get_transfer_editor(actor: AuthenticatedActor, session: DbSession) -> TransferEditor:
    return TransferEditor.model_validate(await transfer_editor(session))


@router.get("/stock/journal/summary")
async def get_journal_summary(
    actor: AuthenticatedActor,
    session: DbSession,
    product_id: str | None = None,
    user_id: str | None = None,
    transaction_type: str | None = None,
) -> JournalSummaryView:
    return await journal_summary(session, product_id, user_id, transaction_type)


@router.get("/stock/entries/native-editor")
async def get_native_entry_editor(
    row: str, actor: AuthenticatedActor, session: DbSession
) -> StockEntryEditor:
    return StockEntryEditor.model_validate(await entry_editor(session, row))


@router.get("/stock/entries/{entry_id}/editor")
async def get_entry_editor(
    entry_id: int, actor: AuthenticatedActor, session: DbSession
) -> StockEntryEditor:
    return StockEntryEditor.model_validate(await entry_editor(session, entry_id))


@router.get("/stock/entries")
async def get_stock_entries(actor: AuthenticatedActor, session: DbSession) -> EntriesView:
    return await entries_view(session)


@router.get("/stock/journal")
async def get_stock_journal(
    actor: AuthenticatedActor,
    session: DbSession,
    product: str | None = None,
    months: str | None = None,
) -> JournalView:
    return await journal_view(session, product, months)
