"""Add micronutrient columns and allergen statuses to nutrition records.

A database that the initial migration created from the current models already has
these columns, so each column is added only when it is missing.
"""

import sqlalchemy as sa
from alembic import op

from grocy.domains.nutrition.schemas import EXTENDED_NUTRIENT_FIELDS

revision = "20261111_0027"
down_revision = "20261029_0026"
branch_labels = None
depends_on = None


def _columns(table: str) -> set[str]:
    return {column["name"] for column in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    present = _columns("product_nutrition")
    for name in EXTENDED_NUTRIENT_FIELDS:
        if name not in present:
            op.add_column("product_nutrition", sa.Column(name, sa.Numeric(15, 6), nullable=True))
    if "allergens_json" not in present:
        op.add_column("product_nutrition", sa.Column("allergens_json", sa.Text(), nullable=True))
    if "allergens_json" not in _columns("nutrition_revisions"):
        op.add_column("nutrition_revisions", sa.Column("allergens_json", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("nutrition_revisions") as batch:
        batch.drop_column("allergens_json")
    with op.batch_alter_table("product_nutrition") as batch:
        batch.drop_column("allergens_json")
        for name in reversed(EXTENDED_NUTRIENT_FIELDS):
            batch.drop_column(name)
