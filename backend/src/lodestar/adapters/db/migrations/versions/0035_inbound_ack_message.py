"""The "Ricevuto" the poller sent for each message (#255), so a reply to it finds the message.

Revision ID: 0035
Revises: 0034
"""

import sqlalchemy as sa
from alembic import op

revision = "0035"
down_revision = "0034"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("inbound_messages", sa.Column("ack_message_id", sa.Integer, nullable=True))


def downgrade() -> None:
    op.drop_column("inbound_messages", "ack_message_id")
