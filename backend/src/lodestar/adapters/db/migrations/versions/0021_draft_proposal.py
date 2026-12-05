"""Trade proposals (issue #139, ADR 0026): a draft read from a broker's purchase, sale or
redemption keeps the trade it proposes, to record with the trade form.

Revision ID: 0021
Revises: 0020
"""

import sqlalchemy as sa
from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Native ADD COLUMN, never a table rebuild: draft_versions rows reference drafts (see 0019).
    op.add_column("drafts", sa.Column("proposal", sa.String, nullable=True))  # JSON


def downgrade() -> None:
    op.execute("ALTER TABLE drafts DROP COLUMN proposal")
