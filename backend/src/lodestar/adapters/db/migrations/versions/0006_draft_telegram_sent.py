"""Drafts remember when they were sent to Telegram with ✅/❌ buttons.

Drafts that already exist count as sent, so the first start after this migration does not
flood the chat with old drafts.

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("drafts", sa.Column("telegram_sent_at", sa.DateTime))
    op.execute("UPDATE drafts SET telegram_sent_at = created_at")


def downgrade() -> None:
    with op.batch_alter_table("drafts") as batch:
        batch.drop_column("telegram_sent_at")
