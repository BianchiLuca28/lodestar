"""Instrument prices: one per instrument per day, with its source (design §5, issue #98).

Revision ID: 0014
Revises: 0013
"""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "prices",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("instrument_id", sa.Integer, sa.ForeignKey("instruments.id"), nullable=False),
        sa.Column("date", sa.Date, nullable=False),
        sa.Column("price", sa.String, nullable=False),
        sa.Column("source", sa.String, nullable=False),
        sa.UniqueConstraint("instrument_id", "date", name="one_price_per_day"),
    )
    op.create_index("ix_prices_instrument_id", "prices", ["instrument_id"])


def downgrade() -> None:
    op.drop_index("ix_prices_instrument_id", "prices")
    op.drop_table("prices")
