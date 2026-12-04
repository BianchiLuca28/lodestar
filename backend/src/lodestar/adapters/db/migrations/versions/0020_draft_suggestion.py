"""Category suggestions for imported bank lines (issue #137, design §6.1): a draft waits in a
queue until the model has suggested its category, and keeps the bank's own category as a hint.

Revision ID: 0020
Revises: 0019
"""

import sqlalchemy as sa
from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Native ADD COLUMN, never a table rebuild: draft_versions rows reference drafts (see 0019).
    op.add_column("drafts", sa.Column("suggestion", sa.String, nullable=True))  # "queued"
    op.add_column("drafts", sa.Column("bank_category", sa.String, nullable=True))


def downgrade() -> None:
    op.execute("ALTER TABLE drafts DROP COLUMN bank_category")
    op.execute("ALTER TABLE drafts DROP COLUMN suggestion")
