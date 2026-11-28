"""updated_at starts equal to created_at (#92): lines left empty by 0011 get their created_at.

The column is not made NOT NULL here: SQLite would rebuild `transactions`, and with foreign
keys on, dropping the old table cascades into the example index and trips over trades and
balance checks. The app requires the value and every write path sets it.

Revision ID: 0012
Revises: 0011
"""

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE transactions SET updated_at = created_at WHERE updated_at IS NULL")


def downgrade() -> None:
    pass  # the values stay; 0011's downgrade drops the column
