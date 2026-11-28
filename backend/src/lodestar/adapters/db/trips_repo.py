"""Trips in SQLite. Every trip is kept, so a message read late still finds the trip it was
sent in (design §7, F9)."""

from datetime import UTC, datetime

from sqlalchemy import Engine
from sqlmodel import Session, col, select

from lodestar.adapters.db.tables import TripRow
from lodestar.domain.trips import Trip, active_trip, start_trip


def _utc(value: datetime) -> datetime:
    # SQLite drops the timezone; every stored datetime is UTC.
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _trip(row: TripRow) -> Trip:
    ended = _utc(row.ended_at) if row.ended_at else None
    return Trip(row.tag, _utc(row.started_at), _utc(row.expires_at), ended)


class TripRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def _rows(self, session: Session) -> list[TripRow]:
        return list(session.exec(select(TripRow).order_by(col(TripRow.started_at))).all())

    def all(self) -> list[Trip]:
        with Session(self._engine) as session:
            return [_trip(row) for row in self._rows(session)]

    def current(self, now: datetime) -> Trip | None:
        return active_trip(self.all(), now)

    def tag_at(self, when: datetime) -> str | None:
        trip = active_trip(self.all(), _utc(when))
        return trip.tag if trip else None

    def end(self, at: datetime) -> Trip | None:
        """End the trip active at `at`; None when there is none."""
        with Session(self._engine) as session:
            rows = [r for r in self._rows(session) if _trip(r).active_at(at)]
            if not rows:
                return None
            for row in rows:
                row.ended_at = at
                session.add(row)
            session.commit()
            return _trip(rows[-1])

    def start(self, tag: str, at: datetime, days: int) -> Trip:
        """Open a trip; the one active until now ends here."""
        self.end(at)
        trip = start_trip(tag, at, days)
        with Session(self._engine) as session:
            session.add(TripRow(tag=trip.tag, started_at=at, expires_at=trip.expires_at))
            session.commit()
        return trip
