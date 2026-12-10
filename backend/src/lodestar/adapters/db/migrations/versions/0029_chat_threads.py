"""Chat threads (issue #188): one row per conversation, listed on the Chat page.

The conversation itself is kept by LangGraph's SQLite checkpointer in its own tables
(`checkpoints`, `writes`), created by the checkpointer in this database, not by migrations.

Revision ID: 0029
Revises: 0028
"""

import sqlalchemy as sa
from alembic import op

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "chat_threads",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("title", sa.String, nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("chat_threads")
