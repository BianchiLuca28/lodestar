"""Bank imports: one row per uploaded statement, and the drafts it created point to it
(issue #134, design §4 flow 4). The file itself is not kept, only its name and the report.

Revision ID: 0019
Revises: 0018
"""

import sqlalchemy as sa
from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "bank_imports",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("account", sa.String, nullable=False),
        sa.Column("format", sa.String, nullable=False),
        sa.Column("file_name", sa.String, nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("rows_read", sa.Integer, nullable=False),
        sa.Column("skipped", sa.String, nullable=False),  # JSON: [{row, reason}]
    )
    # Native ADD COLUMN, never a table rebuild: draft_versions rows reference drafts, and
    # SQLite won't drop the old copy of a table that rows still point to. No foreign-key
    # constraint for the same reason; the repository writes an import and its drafts together.
    op.add_column("drafts", sa.Column("bank_import_id", sa.Integer, nullable=True))
    op.create_index("ix_drafts_bank_import_id", "drafts", ["bank_import_id"])


def downgrade() -> None:
    op.drop_index("ix_drafts_bank_import_id", table_name="drafts")
    op.execute("ALTER TABLE drafts DROP COLUMN bank_import_id")  # native: no rebuild
    op.drop_table("bank_imports")
