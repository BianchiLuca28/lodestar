"""Knowledge index (issue #185): files of knowledge/ and their embedded chunks.

Revision ID: 0028
Revises: 0027
"""

import sqlalchemy as sa
from alembic import op

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "knowledge_files",
        sa.Column("path", sa.String, primary_key=True),
        sa.Column("sha256", sa.String, nullable=False),
        sa.Column("model", sa.String, nullable=False),
        sa.Column("pages", sa.Integer, nullable=True),
        sa.Column("unread_pages", sa.Integer, nullable=False),
        sa.Column("chunks", sa.Integer, nullable=False),
        sa.Column("error", sa.String, nullable=True),
        sa.Column("indexed_at", sa.DateTime, nullable=False),
    )
    op.create_table(
        "knowledge_chunks",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "path",
            sa.String,
            sa.ForeignKey("knowledge_files.path", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("ordinal", sa.Integer, nullable=False),
        sa.Column("section", sa.String, nullable=True),
        sa.Column("page_from", sa.Integer, nullable=True),
        sa.Column("page_to", sa.Integer, nullable=True),
        sa.Column("text", sa.String, nullable=False),
        sa.Column("embedding", sa.LargeBinary, nullable=False),
    )
    op.create_index("ix_knowledge_chunks_path", "knowledge_chunks", ["path"])


def downgrade() -> None:
    op.drop_index("ix_knowledge_chunks_path", "knowledge_chunks")
    op.drop_table("knowledge_chunks")
    op.drop_table("knowledge_files")
