"""Bank formats the user maps once (issue #144, ADR 0024): the header that identifies a bank's
export and which column holds what, read by the same code as the built-in maps.

Revision ID: 0025
Revises: 0024
"""

import sqlalchemy as sa
from alembic import op

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "bank_formats",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("label", sa.String, nullable=False, unique=True),
        sa.Column("header", sa.String, nullable=False),  # JSON list of titles
        sa.Column("columns", sa.String, nullable=False),  # JSON: the user's columns
        sa.Column("created_at", sa.DateTime, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("bank_formats")
