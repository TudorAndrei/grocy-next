"""Lookup lists for the legacy transfer form."""

from sqlalchemy.ext.asyncio import AsyncSession

from grocy.domains.products import lookups


async def transfer_editor(session: AsyncSession) -> dict:
    return {
        **await lookups.product_picker(session),
        "products": await lookups.product_choices(session, own_stock_only=True, in_stock_only=True),
        "locations": await lookups.location_choices(session, active_only=True),
        "units": await lookups.unit_choices(session, active_only=True),
    }
