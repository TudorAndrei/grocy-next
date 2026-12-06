"""Nutrition rows that must go with their product.

The nutrition tables are grocy-next additions without a foreign key into the
pinned Grocy products table, so every product delete path calls this first.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from grocy.domains.nutrition.evidence import delete_unreferenced_files

_EVIDENCE_FILES = (
    "SELECT photo_path FROM nutrition_evidence WHERE nutrition_id IN "
    "(SELECT id FROM product_nutrition WHERE product_id=?)"
)
_STATEMENTS = (
    "DELETE FROM nutrition_proposals WHERE product_id=?",
    "DELETE FROM nutrition_revisions WHERE product_id=?",
    "DELETE FROM nutrition_evidence WHERE nutrition_id IN "
    "(SELECT id FROM product_nutrition WHERE product_id=?)",
    "DELETE FROM product_nutrition WHERE product_id=?",
)


async def delete_product_nutrition(session: AsyncSession, product_id: int) -> None:
    connection = await session.connection()
    files = await connection.exec_driver_sql(_EVIDENCE_FILES, (product_id,))
    photo_paths = files.scalars().all()
    for statement in _STATEMENTS:
        await connection.exec_driver_sql(statement, (product_id,))
    await delete_unreferenced_files(session, photo_paths)
