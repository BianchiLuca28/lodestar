"""Ledger lines remember when they were last edited by hand (#90).

Existing lines stay NULL: no edit is known for them.

Revision ID: 0011
Revises: 0010
"""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("transactions", sa.Column("updated_at", sa.DateTime))


def downgrade() -> None:
    with op.batch_alter_table("transactions") as batch:
        batch.drop_column("updated_at")
