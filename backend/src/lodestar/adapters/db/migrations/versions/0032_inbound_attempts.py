"""Failed attempts (#252): a Telegram message or draft send that keeps failing is given up after a
few tries, so it never blocks the ones after it.

Revision ID: 0032
Revises: 0031
"""

import sqlalchemy as sa
from alembic import op

revision = "0032"
down_revision = "0031"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Plain ADD COLUMN: no table rebuild, so no row of these tables is ever copied or lost.
    op.add_column(
        "inbound_messages",
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
    )
    op.add_column("inbound_messages", sa.Column("failed_at", sa.DateTime, nullable=True))
    op.add_column("inbound_messages", sa.Column("error", sa.String, nullable=True))
    op.add_column(
        "drafts", sa.Column("telegram_attempts", sa.Integer, nullable=False, server_default="0")
    )


def downgrade() -> None:
    # SQLite's own DROP COLUMN: a batch rebuild would drop `drafts`, which other rows reference.
    op.drop_column("drafts", "telegram_attempts")
    op.drop_column("inbound_messages", "error")
    op.drop_column("inbound_messages", "failed_at")
    op.drop_column("inbound_messages", "attempts")
