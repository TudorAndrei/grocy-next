"""Lookup lists for the legacy consume page, including aggregate-only products."""

from sqlalchemy.ext.asyncio import AsyncSession

from grocy.db import rows as db
from grocy.domains.products import lookups


async def consume_editor(session: AsyncSession) -> dict:
    return {
        **await lookups.product_picker(session),
        # Consume includes no-own-stock parents and uses the native binary name order.
        "products": await lookups.product_choices(session, in_stock_only=True, binary_order=True),
        "locations": await lookups.location_choices(session, active_only=False),
        "units": await lookups.unit_choices(session, active_only=False),
        "recipes": await db.rows(
            session, "SELECT id,name FROM recipes WHERE type='normal' ORDER BY name COLLATE NOCASE"
        ),
    }
