"""Each draft version remembers the Telegram message it was sent in.

A reply to that message is a correction of the draft (design §6.1 step 6).

Revision ID: 0007
Revises: 0006
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("draft_versions", sa.Column("telegram_message_id", sa.Integer))
    op.create_index(
        "ix_draft_versions_telegram_message_id", "draft_versions", ["telegram_message_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_draft_versions_telegram_message_id", "draft_versions")
    with op.batch_alter_table("draft_versions") as batch:
        batch.drop_column("telegram_message_id")
