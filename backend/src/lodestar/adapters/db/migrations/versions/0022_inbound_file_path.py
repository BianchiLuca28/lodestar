"""Receipt photos (issue #141): an inbound photo keeps the name of its file under
`data/receipts/`.

Revision ID: 0022
Revises: 0021
"""

import sqlalchemy as sa
from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("inbound_messages", sa.Column("file_path", sa.String, nullable=True))


def downgrade() -> None:
    op.execute("ALTER TABLE inbound_messages DROP COLUMN file_path")
