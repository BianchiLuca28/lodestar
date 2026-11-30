"""Trades remember the lines they wrote: fees, taxes withheld, and whether the app created
them (design §5 `trades`, issue #102). Imported trades link to a line already in the
ledger and own none of it.

Revision ID: 0016
Revises: 0015
"""

import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("trades") as batch:
        batch.add_column(sa.Column("taxes_cents", sa.Integer, nullable=False, server_default="0"))
        batch.add_column(sa.Column("fees_transaction_id", sa.Integer, nullable=True))
        batch.add_column(sa.Column("taxes_transaction_id", sa.Integer, nullable=True))
        batch.add_column(
            sa.Column("owns_lines", sa.Boolean, nullable=False, server_default=sa.false())
        )
        batch.create_foreign_key(
            "fk_trades_fees_transaction", "transactions", ["fees_transaction_id"], ["id"]
        )
        batch.create_foreign_key(
            "fk_trades_taxes_transaction", "transactions", ["taxes_transaction_id"], ["id"]
        )


def downgrade() -> None:
    with op.batch_alter_table("trades") as batch:
        batch.drop_constraint("fk_trades_taxes_transaction", type_="foreignkey")
        batch.drop_constraint("fk_trades_fees_transaction", type_="foreignkey")
        batch.drop_column("owns_lines")
        batch.drop_column("taxes_transaction_id")
        batch.drop_column("fees_transaction_id")
        batch.drop_column("taxes_cents")
