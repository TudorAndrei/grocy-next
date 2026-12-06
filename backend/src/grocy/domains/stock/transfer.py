"""Lookup lists for the legacy transfer form."""

from sqlalchemy.ext.asyncio import AsyncSession

from grocy.domains.products import lookups
from grocy.domains.products.barcode_plugins import barcode_lookup_plugin_name
from grocy.domains.units.service import PICKER_COLUMNS, UnitsService


async def transfer_editor(session: AsyncSession) -> dict:
    return {
        "barcode_lookup_plugin_name": await barcode_lookup_plugin_name(),
        "products": await lookups.product_choices(session, own_stock_only=True, in_stock_only=True),
        "locations": await lookups.location_choices(session, active_only=True),
        "units": await lookups.unit_choices(session, active_only=True),
        "barcodes": await lookups.product_barcodes(session),
        # Do not regenerate, filter, sort, or coerce this saved cache. The native
        # amount picker uses the first matching row and the saved unit names.
        "conversions": await UnitsService(session).cached_conversions(columns=PICKER_COLUMNS),
    }
