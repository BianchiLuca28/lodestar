"""Tradegate is no longer a price source (user's decision, 29/11/2026, issue #99): instruments
set to it move to Borsa Italiana, which covers the same bonds.

Revision ID: 0015
Revises: 0014
"""

from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "UPDATE instruments SET price_provider = 'borsa_italiana'"
        " WHERE price_provider = 'tradegate'"
    )


def downgrade() -> None:
    pass  # which instruments used Tradegate is not kept
