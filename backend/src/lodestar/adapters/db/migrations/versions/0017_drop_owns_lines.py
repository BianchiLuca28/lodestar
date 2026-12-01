"""Every trade owns its ledger lines (ADR 0023), so the flag that told converted trades apart
goes (issue #123). A database with trades the one-time conversion never reached is refused:
it must run `make own-trades` from a release that still has it.

Revision ID: 0017
Revises: 0016
"""

import sqlalchemy as sa
from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    unconverted = (
        op.get_bind()
        .execute(sa.text("SELECT COUNT(*) FROM trades WHERE NOT owns_lines"))
        .scalar_one()
    )
    if unconverted:
        raise RuntimeError(
            f"{unconverted} trade(s) don't own their ledger lines yet. Check out a release"
            " before #123, run `make own-trades` (then with ARGS=--apply), and update again."
        )
    with op.batch_alter_table("trades") as batch:
        batch.drop_column("owns_lines")


def downgrade() -> None:
    with op.batch_alter_table("trades") as batch:
        batch.add_column(
            sa.Column("owns_lines", sa.Boolean, nullable=False, server_default=sa.true())
        )
