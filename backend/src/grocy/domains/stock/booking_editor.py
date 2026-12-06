"""Lookup lists and stock fields shared by purchase and inventory forms."""

from sqlalchemy.ext.asyncio import AsyncSession

from grocy.domains.custom_data import service as custom_data
from grocy.domains.products import lookups


async def booking_editor(session: AsyncSession, *, include_inactive_units: bool) -> dict:
    return {
        **await lookups.product_picker(session),
        "products": await lookups.product_choices(session, own_stock_only=True),
        "locations": await lookups.location_choices(session, active_only=True),
        "stores": await lookups.active_choices(session, "shopping_locations"),
        "units": await lookups.unit_choices(session, active_only=not include_inactive_units),
        "fields": await custom_data.fields(session, "stock", columns=custom_data.EDITOR_COLUMNS),
    }
