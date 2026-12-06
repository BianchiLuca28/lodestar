"""Document reading (issue #156): an inbound photo keeps the text the OCR model read from it.

Revision ID: 0023
Revises: 0022
"""

import sqlalchemy as sa
from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("inbound_messages", sa.Column("ocr_text", sa.String, nullable=True))


def downgrade() -> None:
    op.execute("ALTER TABLE inbound_messages DROP COLUMN ocr_text")
