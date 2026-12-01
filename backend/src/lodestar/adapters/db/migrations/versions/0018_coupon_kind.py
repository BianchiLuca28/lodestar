"""Bonds have a coupon kind: fixed, zero or step-up, with a step-up's schedule of rates
(design §5 `instruments`, issue #111). Bonds with a rate become fixed; those without one stay
not filled in, since an empty coupon can't tell a zero-coupon bond from a missing rate.

Revision ID: 0018
Revises: 0017
"""

import sqlalchemy as sa
from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("instruments") as batch:
        batch.add_column(sa.Column("coupon_kind", sa.String, nullable=True))
        batch.add_column(sa.Column("coupon_steps", sa.String, nullable=True))
    op.execute(
        "UPDATE instruments SET coupon_kind = 'fixed'"
        " WHERE asset_class = 'govt_bond' AND coupon_rate IS NOT NULL"
    )


def downgrade() -> None:
    # A step-up's schedule has nowhere to go before 0018: its bond goes back to not filled in.
    op.execute(
        "UPDATE instruments SET coupon_dates = NULL WHERE coupon_kind = 'step_up'"
    )
    with op.batch_alter_table("instruments") as batch:
        batch.drop_column("coupon_steps")
        batch.drop_column("coupon_kind")
