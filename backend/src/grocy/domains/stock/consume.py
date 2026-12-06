"""Lookup lists for the legacy consume page, including aggregate-only products."""

from sqlalchemy.ext.asyncio import AsyncSession

from grocy.db import rows as db
from grocy.domains.products import lookups
from grocy.domains.products.barcode_plugins import barcode_lookup_plugin_name
from grocy.domains.units.service import PICKER_COLUMNS, UnitsService


async def consume_editor(session: AsyncSession) -> dict:
    return {
        "barcode_lookup_plugin_name": await barcode_lookup_plugin_name(),
        # Consume includes no-own-stock parents and uses the native binary name order.
        "products": await lookups.product_choices(session, in_stock_only=True, binary_order=True),
        "locations": await lookups.location_choices(session, active_only=False),
        "units": await lookups.unit_choices(session, active_only=False),
        "barcodes": await lookups.product_barcodes(session),
        # Keep saved order, factor text, unit names, and disconnected rows intact.
        "conversions": await UnitsService(session).cached_conversions(columns=PICKER_COLUMNS),
        "recipes": await db.rows(
            session, "SELECT id,name FROM recipes WHERE type='normal' ORDER BY name COLLATE NOCASE"
        ),
    }
