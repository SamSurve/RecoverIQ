"""add nullable branch, region, and portfolio_code org fields

Revision ID: 0002_add_org_fields
Revises: 0001_initial_schema
Create Date: 2026-12-21
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002_add_org_fields"
down_revision: str | Sequence[str] | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.add_column(sa.Column("branch", sa.String(length=80), nullable=True))
        batch_op.add_column(sa.Column("region", sa.String(length=80), nullable=True))
        batch_op.create_index(batch_op.f("ix_users_branch"), ["branch"], unique=False)
        batch_op.create_index(batch_op.f("ix_users_region"), ["region"], unique=False)

    with op.batch_alter_table("cases", schema=None) as batch_op:
        batch_op.add_column(sa.Column("branch", sa.String(length=80), nullable=True))
        batch_op.add_column(sa.Column("region", sa.String(length=80), nullable=True))
        batch_op.add_column(sa.Column("portfolio_code", sa.String(length=64), nullable=True))
        batch_op.create_index(batch_op.f("ix_cases_branch"), ["branch"], unique=False)
        batch_op.create_index(batch_op.f("ix_cases_region"), ["region"], unique=False)
        batch_op.create_index(batch_op.f("ix_cases_portfolio_code"), ["portfolio_code"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("cases", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_cases_portfolio_code"))
        batch_op.drop_index(batch_op.f("ix_cases_region"))
        batch_op.drop_index(batch_op.f("ix_cases_branch"))
        batch_op.drop_column("portfolio_code")
        batch_op.drop_column("region")
        batch_op.drop_column("branch")

    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_users_region"))
        batch_op.drop_index(batch_op.f("ix_users_branch"))
        batch_op.drop_column("region")
        batch_op.drop_column("branch")
