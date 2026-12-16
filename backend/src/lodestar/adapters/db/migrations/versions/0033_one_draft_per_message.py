"""One draft per Telegram message (#253): a unique index, so an app stopped between saving a draft
and marking its message handled can never make a second one.

Duplicates left by earlier stops keep their lines and history; only the later ones lose the link
to the message (the first draft keeps it), so the index can be built. Nothing is deleted.

Revision ID: 0033
Revises: 0032
"""

import sqlalchemy as sa
from alembic import op

revision = "0033"
down_revision = "0032"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "UPDATE drafts SET inbound_message_id = NULL WHERE inbound_message_id IS NOT NULL"
        " AND id > (SELECT MIN(d.id) FROM drafts d"
        " WHERE d.inbound_message_id = drafts.inbound_message_id)"
    )
    op.create_index(
        "uq_drafts_inbound_message",
        "drafts",
        ["inbound_message_id"],
        unique=True,
        sqlite_where=sa.text("inbound_message_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_drafts_inbound_message", table_name="drafts")
