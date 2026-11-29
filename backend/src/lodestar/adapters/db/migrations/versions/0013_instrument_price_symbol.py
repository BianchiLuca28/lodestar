"""Instruments get a price symbol (yfinance only); those without a price source become manual (#97).

Revision ID: 0013
Revises: 0012
"""

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("instruments", sa.Column("price_symbol", sa.String))
    op.execute("UPDATE instruments SET price_provider = 'manual' WHERE price_provider IS NULL")


def downgrade() -> None:
    with op.batch_alter_table("instruments") as batch:
        batch.drop_column("price_symbol")
