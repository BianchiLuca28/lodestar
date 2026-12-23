"""A chat question waiting for its answer (#256): saved before the agent starts, cleared when
the answer is stored, so one left by a restart, a Stop or an error shows as interrupted.

Revision ID: 0036
Revises: 0035
"""

import sqlalchemy as sa
from alembic import op

revision = "0036"
down_revision = "0035"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("chat_threads", sa.Column("pending_question", sa.String, nullable=True))
    op.add_column("chat_threads", sa.Column("pending_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("chat_threads", "pending_at")
    op.drop_column("chat_threads", "pending_question")
