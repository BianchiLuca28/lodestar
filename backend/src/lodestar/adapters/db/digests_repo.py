"""Monthly digests in SQLite (#172): one row per month, so it is built and sent once."""

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import Engine
from sqlmodel import Session, col, select

from lodestar.adapters.db.tables import DigestRow


def _utc(value: datetime | None) -> datetime | None:
    # SQLite drops the timezone; every stored datetime is UTC.
    return value.replace(tzinfo=UTC) if value and not value.tzinfo else value


@dataclass(frozen=True)
class StoredDigest:
    month: str  # YYYY-MM
    text: str
    built_at: datetime
    sent_at: datetime | None


def _stored(row: DigestRow) -> StoredDigest:
    built = _utc(row.built_at)
    assert built is not None
    return StoredDigest(row.month, row.text, built, _utc(row.sent_at))


class DigestRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def get(self, month: str) -> StoredDigest | None:
        with Session(self._engine) as session:
            row = session.get(DigestRow, month)
            return _stored(row) if row else None

    def latest(self) -> StoredDigest | None:
        with Session(self._engine) as session:
            row = session.exec(select(DigestRow).order_by(col(DigestRow.month).desc())).first()
            return _stored(row) if row else None

    def add(self, month: str, text: str, built_at: datetime) -> StoredDigest:
        with Session(self._engine) as session:
            row = DigestRow(month=month, text=text, built_at=built_at)
            session.add(row)
            session.commit()
            session.refresh(row)
            return _stored(row)

    def mark_sent(self, month: str, at: datetime | None) -> None:
        """`None`: not sent after all (the send failed), so it goes out next hour."""
        with Session(self._engine) as session:
            row = session.get(DigestRow, month)
            if row is not None:
                row.sent_at = at
                session.add(row)
                session.commit()
