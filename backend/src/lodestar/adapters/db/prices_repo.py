"""Instrument prices in SQLite (design §5 `prices`, issue #98)."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import Engine, func
from sqlmodel import Session, col, select

from lodestar.adapters.db.tables import AppState, PriceRow, Trade
from lodestar.domain.prices import replaces


def _attempt_key(instrument_id: int) -> str:
    return f"prices.attempted_on.{instrument_id}"


@dataclass(frozen=True)
class StoredPrice:
    date: date
    price: Decimal
    source: str


class PriceRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def save(self, instrument_id: int, prices: Iterable[tuple[date, Decimal]], source: str) -> int:
        """Stores one price per day; a day already priced by the user keeps their price.
        Returns how many days were written."""
        written = 0
        with Session(self._engine) as session:
            for day, price in prices:
                row = session.exec(
                    select(PriceRow).where(
                        PriceRow.instrument_id == instrument_id, PriceRow.date == day
                    )
                ).first()
                if row is None:
                    row = PriceRow(instrument_id=instrument_id, date=day, price="", source=source)
                elif not replaces(source, row.source):
                    continue
                row.price, row.source = str(price), source
                session.add(row)
                written += 1
            session.commit()
        return written

    def newest(self, instrument_id: int) -> date | None:
        with Session(self._engine) as session:
            query = select(func.max(PriceRow.date)).where(PriceRow.instrument_id == instrument_id)
            newest: date | None = session.exec(query).one()
            return newest

    def latest(self) -> dict[int, StoredPrice]:
        """Each priced instrument's most recent price."""
        with Session(self._engine) as session:
            rows = session.exec(select(PriceRow).order_by(col(PriceRow.date))).all()
        return {r.instrument_id: StoredPrice(r.date, Decimal(r.price), r.source) for r in rows}

    def count(self, instrument_id: int) -> int:
        with Session(self._engine) as session:
            query = select(func.count()).where(PriceRow.instrument_id == instrument_id)
            return int(session.exec(query).one())

    def first_trade(self, instrument_id: int) -> date | None:
        with Session(self._engine) as session:
            query = select(func.min(Trade.date)).where(Trade.instrument_id == instrument_id)
            first: date | None = session.exec(query).one()
            return first

    def attempted_on(self, instrument_id: int) -> date | None:
        """The day of the last successful fetch attempt (app_state), if any."""
        with Session(self._engine) as session:
            row = session.get(AppState, _attempt_key(instrument_id))
            return date.fromisoformat(row.value) if row else None

    def mark_attempted(self, instrument_id: int, day: date) -> None:
        key = _attempt_key(instrument_id)
        with Session(self._engine) as session:
            row = session.get(AppState, key) or AppState(key=key, value="")
            row.value = day.isoformat()
            session.add(row)
            session.commit()
