"""Drafts remember when their Telegram message last showed the outcome (ADR 0022).

Drafts decided before this migration count as shown, so the chat is not edited after the fact.

Revision ID: 0009
Revises: 0008
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("drafts", sa.Column("telegram_closed_at", sa.DateTime))
    op.execute("UPDATE drafts SET telegram_closed_at = decided_at WHERE status != 'pending'")


def downgrade() -> None:
    with op.batch_alter_table("drafts") as batch:
        batch.drop_column("telegram_closed_at")
