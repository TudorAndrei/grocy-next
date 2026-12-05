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
    op.execute(
        "INSERT INTO user_permissions (user_id, permission_id) "
        "SELECT id, 1 FROM users WHERE NOT EXISTS "
        "(SELECT 1 FROM user_permissions WHERE user_id = users.id)"
    )


def downgrade() -> None:
    op.drop_table("user_permissions")
    op.drop_table("equipment")
