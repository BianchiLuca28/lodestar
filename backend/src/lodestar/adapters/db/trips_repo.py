"""Trips in SQLite. Every trip is kept, so a message read late still finds the trip it was
sent in (design §7, F9)."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import Engine
from sqlmodel import Session, col, select

from lodestar.adapters.db.tables import TripRow
from lodestar.domain.trips import Trip, active_trip, needs_announcement, start_trip


@dataclass(frozen=True)
class Started:
    trip: Trip
    replaced: Trip | None = None  # the other trip that was active, now ended
    extended: bool = False  # the same trip was active: only its expiry moved


def _utc(value: datetime) -> datetime:
    # SQLite drops the timezone; every stored datetime is UTC.
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _trip(row: TripRow) -> Trip:
    return Trip(
        row.tag,
        _utc(row.started_at),
        _utc(row.expires_at),
        _utc(row.ended_at) if row.ended_at else None,
        _utc(row.announced_at) if row.announced_at else None,
        row.id,
    )


class TripRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def _rows(self, session: Session) -> list[TripRow]:
        return list(session.exec(select(TripRow).order_by(col(TripRow.started_at))).all())

    def all(self) -> list[Trip]:
        with Session(self._engine) as session:
            return [_trip(row) for row in self._rows(session)]

    def current(self, now: datetime) -> Trip | None:
        return active_trip(self.all(), _utc(now))

    def tag_at(self, when: datetime) -> str | None:
        trip = self.current(when)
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

    def start(self, tag: str, at: datetime, days: int) -> Started:
        """Open a trip. The same trip again is extended (`days` from now); another active trip
        ends here."""
        current = self.current(at)
        if current is not None and current.id is not None and current.tag == tag:
            with Session(self._engine) as session:
                row = session.get(TripRow, current.id)
                assert row is not None
                row.expires_at = at + timedelta(days=days)
                session.add(row)
                session.commit()
                session.refresh(row)
                return Started(_trip(row), extended=True)
        replaced = self.end(at)
        trip = start_trip(tag, at, days)
        with Session(self._engine) as session:
            row = TripRow(tag=trip.tag, started_at=at, expires_at=trip.expires_at)
            session.add(row)
            session.commit()
            session.refresh(row)
            return Started(_trip(row), replaced=replaced)

    def expired_unannounced(self, now: datetime) -> list[Trip]:
        return [t for t in self.all() if needs_announcement(t, _utc(now))]

    def mark_announced(self, trip_id: int, when: datetime) -> None:
        with Session(self._engine) as session:
            row = session.get(TripRow, trip_id)
            if row is not None:
                row.announced_at = when
                session.add(row)
                session.commit()
