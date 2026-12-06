"""Receipt uploads (issue #142): a draft keeps its photo and the text read from it, whether the
photo came from Telegram or from the Inbox; the OCR text moves there from inbound_messages.

Revision ID: 0024
Revises: 0023
"""

import sqlalchemy as sa
from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("drafts", sa.Column("photo_file", sa.String, nullable=True))
    op.add_column("drafts", sa.Column("photo_text", sa.String, nullable=True))
    op.execute(
        "UPDATE drafts SET"
        " photo_file = (SELECT file_path FROM inbound_messages i"
        "               WHERE i.id = drafts.inbound_message_id),"
        " photo_text = (SELECT ocr_text FROM inbound_messages i"
        "               WHERE i.id = drafts.inbound_message_id)"
        " WHERE source = 'receipt'"
    )
    op.execute("ALTER TABLE inbound_messages DROP COLUMN ocr_text")


def downgrade() -> None:
    op.add_column("inbound_messages", sa.Column("ocr_text", sa.String, nullable=True))
    op.execute(
        "UPDATE inbound_messages SET ocr_text = (SELECT photo_text FROM drafts d"
        " WHERE d.inbound_message_id = inbound_messages.id AND d.photo_text IS NOT NULL)"
    )
    op.execute("ALTER TABLE drafts DROP COLUMN photo_text")
    op.execute("ALTER TABLE drafts DROP COLUMN photo_file")
