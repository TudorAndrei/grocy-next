"""Nutrition rows that must go with their product.

The nutrition tables are grocy-next additions without a foreign key into the
pinned Grocy products table, so every product delete path calls this first.
"""

from sqlalchemy.ext.asyncio import AsyncSession

_STATEMENTS = (
    "DELETE FROM nutrition_proposals WHERE product_id=?",
    "DELETE FROM nutrition_revisions WHERE product_id=?",
    "DELETE FROM nutrition_evidence WHERE nutrition_id IN "
    "(SELECT id FROM product_nutrition WHERE product_id=?)",
    "DELETE FROM product_nutrition WHERE product_id=?",
)


async def delete_product_nutrition(session: AsyncSession, product_id: int) -> None:
    connection = await session.connection()
    for statement in _STATEMENTS:
        await connection.exec_driver_sql(statement, (product_id,))
