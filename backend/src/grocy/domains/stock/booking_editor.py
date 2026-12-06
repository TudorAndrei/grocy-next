"""Lookup lists and stock fields shared by purchase and inventory forms."""

from sqlalchemy.ext.asyncio import AsyncSession

from grocy.domains.custom_data import service as custom_data
from grocy.domains.products import lookups
from grocy.domains.products.barcode_plugins import barcode_lookup_plugin_name
from grocy.domains.units.service import PICKER_COLUMNS, UnitsService


async def booking_editor(session: AsyncSession, *, include_inactive_units: bool) -> dict:
    return {
        "barcode_lookup_plugin_name": await barcode_lookup_plugin_name(),
        "products": await lookups.product_choices(session, own_stock_only=True),
        "locations": await lookups.location_choices(session, active_only=True),
        "stores": await lookups.active_choices(session, "shopping_locations"),
        "units": await lookups.unit_choices(session, active_only=not include_inactive_units),
        "barcodes": await lookups.product_barcodes(session),
        # The native picker uses the first matching saved row and its unit names.
        "conversions": await UnitsService(session).cached_conversions(columns=PICKER_COLUMNS),
        "fields": await custom_data.fields(session, "stock", columns=custom_data.EDITOR_COLUMNS),
    }
