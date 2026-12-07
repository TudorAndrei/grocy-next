"""Add micronutrient columns and allergen statuses to nutrition records.

A database that revision 0001 created already has these columns, so each column is
added only when it is missing.
"""

import sqlalchemy as sa
from alembic import op

revision = "20261111_0027"
down_revision = "20261029_0026"
branch_labels = None
depends_on = None

EXTENDED_NUTRIENT_FIELDS = (
    "monounsaturated_fat_g",
    "polyunsaturated_fat_g",
    "trans_fat_g",
    "cholesterol_mg",
    "sodium_mg",
    "polyols_g",
    "starch_g",
    "added_sugars_g",
    "vitamin_a_ug",
    "vitamin_d_ug",
    "vitamin_e_mg",
    "vitamin_k_ug",
    "vitamin_c_mg",
    "thiamin_mg",
    "riboflavin_mg",
    "niacin_mg",
    "vitamin_b6_mg",
    "folate_ug",
    "vitamin_b12_ug",
    "biotin_ug",
    "pantothenic_acid_mg",
    "potassium_mg",
    "chloride_mg",
    "calcium_mg",
    "phosphorus_mg",
    "magnesium_mg",
    "iron_mg",
    "zinc_mg",
    "copper_mg",
    "manganese_mg",
    "fluoride_mg",
    "selenium_ug",
    "chromium_ug",
    "molybdenum_ug",
    "iodine_ug",
)


def _columns(table: str) -> set[str] | None:
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table(table):
        return None
    return {column["name"] for column in inspector.get_columns(table)}


def upgrade() -> None:
    present = _columns("product_nutrition")
    if present is not None:
        for name in EXTENDED_NUTRIENT_FIELDS:
            if name not in present:
                op.add_column(
                    "product_nutrition", sa.Column(name, sa.Numeric(15, 6), nullable=True)
                )
        if "allergens_json" not in present:
            op.add_column(
                "product_nutrition", sa.Column("allergens_json", sa.Text(), nullable=True)
            )
    revisions = _columns("nutrition_revisions")
    if revisions is not None and "allergens_json" not in revisions:
        op.add_column("nutrition_revisions", sa.Column("allergens_json", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("nutrition_revisions") as batch:
        batch.drop_column("allergens_json")
    with op.batch_alter_table("product_nutrition") as batch:
        batch.drop_column("allergens_json")
        for name in reversed(EXTENDED_NUTRIENT_FIELDS):
            batch.drop_column(name)
