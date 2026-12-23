"""Knowledge files that fail are retried with a growing wait, and scanned pages are cached
(#260): one file's OCR timeout no longer stops the others, and a scan cut short resumes.

Revision ID: 0037
Revises: 0036
"""

import sqlalchemy as sa
from alembic import op

revision = "0037"
down_revision = "0036"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("knowledge_files", sa.Column("failure", sa.String, nullable=True))
    op.add_column(
        "knowledge_files",
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
    )
    op.add_column("knowledge_files", sa.Column("retry_at", sa.DateTime(), nullable=True))
    op.create_table(
        "knowledge_ocr_pages",
        sa.Column("sha256", sa.String, primary_key=True),
        sa.Column("page", sa.Integer, primary_key=True),
        sa.Column("text", sa.String, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("knowledge_ocr_pages")
    op.drop_column("knowledge_files", "retry_at")
    op.drop_column("knowledge_files", "attempts")
    op.drop_column("knowledge_files", "failure")
