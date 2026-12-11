"""Knowledge index sources (issue #194): the user's knowledge/ and Lodestar's own manual, side
by side. Files are keyed by (source, path); what was indexed stays, as source "knowledge".

Revision ID: 0030
Revises: 0029
"""

import sqlalchemy as sa
from alembic import op

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None

FILE_COLUMNS = "path, sha256, model, pages, unread_pages, chunks, error, indexed_at"
CHUNK_COLUMNS = "id, path, ordinal, section, page_from, page_to, text, embedding"


def _files(name: str, with_source: bool) -> None:
    columns = [sa.Column("source", sa.String, nullable=False)] if with_source else []
    op.create_table(
        name,
        *columns,
        sa.Column("path", sa.String, nullable=False),
        sa.Column("sha256", sa.String, nullable=False),
        sa.Column("model", sa.String, nullable=False),
        sa.Column("pages", sa.Integer, nullable=True),
        sa.Column("unread_pages", sa.Integer, nullable=False),
        sa.Column("chunks", sa.Integer, nullable=False),
        sa.Column("error", sa.String, nullable=True),
        sa.Column("indexed_at", sa.DateTime, nullable=False),
        sa.PrimaryKeyConstraint(*(["source", "path"] if with_source else ["path"])),
    )


def _chunks(name: str, files: str, with_source: bool) -> None:
    keys = ["source", "path"] if with_source else ["path"]
    columns = [sa.Column("source", sa.String, nullable=False)] if with_source else []
    op.create_table(
        name,
        sa.Column("id", sa.Integer, primary_key=True),
        *columns,
        sa.Column("path", sa.String, nullable=False),
        sa.Column("ordinal", sa.Integer, nullable=False),
        sa.Column("section", sa.String, nullable=True),
        sa.Column("page_from", sa.Integer, nullable=True),
        sa.Column("page_to", sa.Integer, nullable=True),
        sa.Column("text", sa.String, nullable=False),
        sa.Column("embedding", sa.LargeBinary, nullable=False),
        sa.ForeignKeyConstraint(keys, [f"{files}.{k}" for k in keys], ondelete="CASCADE"),
    )


def upgrade() -> None:
    _files("knowledge_files_new", with_source=True)
    _chunks("knowledge_chunks_new", "knowledge_files_new", with_source=True)  # renamed below
    op.execute(
        f"INSERT INTO knowledge_files_new (source, {FILE_COLUMNS})"
        f" SELECT 'knowledge', {FILE_COLUMNS} FROM knowledge_files"
    )
    op.execute(
        f"INSERT INTO knowledge_chunks_new (source, {CHUNK_COLUMNS})"
        f" SELECT 'knowledge', {CHUNK_COLUMNS} FROM knowledge_chunks"
    )
    op.drop_index("ix_knowledge_chunks_path", "knowledge_chunks")
    op.drop_table("knowledge_chunks")
    op.drop_table("knowledge_files")
    op.rename_table("knowledge_files_new", "knowledge_files")
    op.rename_table("knowledge_chunks_new", "knowledge_chunks")
    op.create_index("ix_knowledge_chunks_source_path", "knowledge_chunks", ["source", "path"])


def downgrade() -> None:
    _files("knowledge_files_old", with_source=False)
    _chunks("knowledge_chunks_old", "knowledge_files_old", with_source=False)
    op.execute(
        f"INSERT INTO knowledge_files_old ({FILE_COLUMNS})"
        f" SELECT {FILE_COLUMNS} FROM knowledge_files WHERE source = 'knowledge'"
    )
    op.execute(
        f"INSERT INTO knowledge_chunks_old ({CHUNK_COLUMNS})"
        f" SELECT {CHUNK_COLUMNS} FROM knowledge_chunks WHERE source = 'knowledge'"
    )
    op.drop_index("ix_knowledge_chunks_source_path", "knowledge_chunks")
    op.drop_table("knowledge_chunks")
    op.drop_table("knowledge_files")
    op.rename_table("knowledge_files_old", "knowledge_files")
    op.rename_table("knowledge_chunks_old", "knowledge_chunks")
    op.create_index("ix_knowledge_chunks_path", "knowledge_chunks", ["path"])
