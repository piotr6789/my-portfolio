"""Initial schema: accounts, instruments, ledger, prices, FX rates, targets.

Revision ID: 0001
Revises:
"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

DECIMAL = sa.String(64)  # decimals are stored as text (see db/types.py)


def upgrade() -> None:
    op.create_table(
        "accounts",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("broker", sa.String(32), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
    )
    op.create_table(
        "instruments",
        sa.Column("symbol", sa.String(32), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("country", sa.String(2), nullable=False),
        sa.Column("exchange", sa.String(64)),
        sa.Column("price_unit", sa.String(8), nullable=False),
        sa.Column("sleeve", sa.String(16), nullable=False),
        sa.Column("multiplier", DECIMAL),
        sa.Column("tick_size", DECIMAL),
        sa.Column("expiry", sa.Date()),
        sa.Column("underlying", sa.String(32)),
        sa.Column("provider", sa.String(16), nullable=False),
        sa.Column("provider_symbol", sa.String(64), nullable=False),
        sa.Column("synthetic", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "ledger_entries",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("natural_key", sa.String(128), nullable=False, unique=True),
        sa.Column("account_id", sa.String(32), sa.ForeignKey("accounts.id"), nullable=False),
        sa.Column("occurred_on", sa.Date(), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("symbol", sa.String(32)),
        sa.Column("payload", sa.JSON(), nullable=False),
    )
    op.create_index("ix_ledger_account_day", "ledger_entries", ["account_id", "occurred_on"])
    op.create_index("ix_ledger_entries_occurred_on", "ledger_entries", ["occurred_on"])
    op.create_index("ix_ledger_entries_symbol", "ledger_entries", ["symbol"])
    op.create_table(
        "price_points",
        sa.Column("symbol", sa.String(32), sa.ForeignKey("instruments.symbol"), primary_key=True),
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("close", DECIMAL, nullable=False),
        sa.Column("source", sa.String(16), nullable=False),
    )
    op.create_table(
        "fx_rates",
        sa.Column("currency", sa.String(3), primary_key=True),
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("rate", DECIMAL, nullable=False),
        sa.Column("source", sa.String(16), nullable=False),
    )
    op.create_table(
        "targets",
        sa.Column("sleeve", sa.String(16), primary_key=True),
        sa.Column("percent", DECIMAL, nullable=False),
    )
    op.create_table(
        "meta",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("value", sa.Text(), nullable=False),
    )


def downgrade() -> None:
    for table in (
        "meta",
        "targets",
        "fx_rates",
        "price_points",
        "ledger_entries",
        "instruments",
        "accounts",
    ):
        op.drop_table(table)
