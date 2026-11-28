"""Trips remember when the bot announced that they expired (#82).

Trips already expired count as announced, so the first start after this migration does not
send messages about old trips.

Revision ID: 0010
Revises: 0009
"""

from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("trips", sa.Column("announced_at", sa.DateTime))
    trips = sa.table("trips", sa.column("expires_at", sa.DateTime), sa.column("announced_at"))
    now = datetime.now(UTC).replace(tzinfo=None)  # stored datetimes are naive UTC
    op.execute(
        trips.update().where(trips.c.expires_at <= now).values(announced_at=trips.c.expires_at)
    )


def downgrade() -> None:
    with op.batch_alter_table("trips") as batch:
        batch.drop_column("announced_at")
