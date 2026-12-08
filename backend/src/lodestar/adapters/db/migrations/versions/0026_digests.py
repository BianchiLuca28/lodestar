"""Monthly digests (issue #172): one per month, stored so a restart never sends it twice.

Revision ID: 0026
Revises: 0025
"""

import sqlalchemy as sa
from alembic import op

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "digests",
        sa.Column("month", sa.String, primary_key=True),
        sa.Column("text", sa.String, nullable=False),
        sa.Column("built_at", sa.DateTime, nullable=False),
        sa.Column("sent_at", sa.DateTime, nullable=True),
    )


def downgrade() -> None:
    op.drop_table("digests")
