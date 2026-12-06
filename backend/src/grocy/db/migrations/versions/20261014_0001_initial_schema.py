"""initial schema with nutrition extensions

Revision ID: 20261014_0001
Revises:
Create Date: 2026-10-14
"""

from collections.abc import Sequence

from alembic import op

from grocy.db.migrations.pinned import project_models

revision: str = "20261014_0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    project_models.create_missing_tables(op.get_bind(), list(project_models.TABLES))


def downgrade() -> None:
    bind = op.get_bind()
    for statement in project_models.DROP:
        bind.exec_driver_sql(statement)
