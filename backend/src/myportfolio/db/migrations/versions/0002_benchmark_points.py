"""Index levels for comparing the portfolio with the market.

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "benchmark_points",
        sa.Column("key", sa.String(16), primary_key=True),
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("close", sa.String(64), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("benchmark_points")
