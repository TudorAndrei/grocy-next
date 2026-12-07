"""Add custom entities and fields from the Grocy contract."""

from alembic import op
from sqlalchemy import inspect

from grocy.db.migrations.pinned import project_models

revision = "20261015_0003"
down_revision = "20261015_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if inspect(bind).has_table("recipes") and any(
        constraint["column_names"] == ["name"]
        for constraint in inspect(bind).get_unique_constraints("recipes")
    ):
        with op.batch_alter_table(
            "recipes", naming_convention={"uq": "uq_%(table_name)s_%(column_0_name)s"}
        ) as batch:
            batch.drop_constraint("uq_recipes_name", type_="unique")
    # Later revisions handle these column conversions.
    deferred_columns = {
        # Revision 0018 owns the field ID backfill for legacy name-based values.
        "userfield_values": {"field_id"},
        "chores": {
            "period_interval",
            "active",
            "consume_product_on_execution",
            "product_id",
            "product_amount",
        },
        "chores_log": {"scheduled_execution_time"},
        "batteries": {"active"},
        "task_categories": {"active"},
    }
    for table, columns in project_models.COLUMNS.items():
        if not inspect(bind).has_table(table):
            project_models.create_table(bind, table)
            continue
        present = {column["name"] for column in inspect(bind).get_columns(table)}
        for column in columns:
            if column not in present and column not in deferred_columns.get(table, set()):
                project_models.add_column(bind, table, column)


def downgrade() -> None:
    # Keep user data when reverting application code. Restore a database backup to remove fields.
    pass
