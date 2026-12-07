"""Add equipment and persistent permissions."""

from alembic import op

from grocy.db.migrations.pinned import project_models

revision = "20261015_0002"
down_revision = "20261014_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    project_models.create_missing_tables(op.get_bind(), ["equipment"])
    project_models.create_missing_tables(op.get_bind(), ["user_permissions"])
    project_models.grant_admin_to_users_without_permissions(op.get_bind())


def downgrade() -> None:
    op.drop_table("user_permissions")
    op.drop_table("equipment")
