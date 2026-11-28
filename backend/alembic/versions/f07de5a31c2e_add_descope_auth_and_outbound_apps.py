"""add Descope identity and integration ownership fields

Revision ID: f07de5a31c2e
Revises: d8e37fbc6a21
Create Date: 2026-11-28 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "f07de5a31c2e"
down_revision: str | None = "d8e37fbc6a21"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("descope_user_id", sa.String(length=255), nullable=True))
    op.create_unique_constraint("uq_users_descope_user_id", "users", ["descope_user_id"])
    op.add_column("integrations", sa.Column("connected_by_user_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_integrations_connected_by_user_id_users",
        "integrations",
        "users",
        ["connected_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_integrations_connected_by_user_id", "integrations", ["connected_by_user_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_integrations_connected_by_user_id", table_name="integrations")
    op.drop_constraint(
        "fk_integrations_connected_by_user_id_users", "integrations", type_="foreignkey"
    )
    op.drop_column("integrations", "connected_by_user_id")
    op.drop_constraint("uq_users_descope_user_id", "users", type_="unique")
    op.drop_column("users", "descope_user_id")
