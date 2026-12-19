"""Edited messages and messages Lodestar can't read (#254): two plain columns on inbound_messages,
so the table is never rebuilt (drafts reference it).

Revision ID: 0034
Revises: 0033
"""

import sqlalchemy as sa
from alembic import op

revision = "0034"
down_revision = "0033"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "inbound_messages",
        sa.Column("edited", sa.Boolean, nullable=False, server_default=sa.false()),
    )
    op.add_column("inbound_messages", sa.Column("media", sa.String, nullable=True))


def downgrade() -> None:
    op.drop_column("inbound_messages", "media")
    op.drop_column("inbound_messages", "edited")
