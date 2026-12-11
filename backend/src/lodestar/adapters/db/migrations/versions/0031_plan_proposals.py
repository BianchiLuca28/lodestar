"""Plan proposals (issue #195, ADR 0032): the user's answers, waiting for "Applica" on Piano.

Revision ID: 0031
Revises: 0030
"""

import sqlalchemy as sa
from alembic import op

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "plan_proposals",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("status", sa.String, nullable=False),
        sa.Column("proposal", sa.String, nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("decided_at", sa.DateTime, nullable=True),
        sa.CheckConstraint("status IN ('pending', 'applied', 'discarded')", name="known_status"),
    )


def downgrade() -> None:
    op.drop_table("plan_proposals")
