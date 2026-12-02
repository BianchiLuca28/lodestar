"""Instrument prices in SQLite (design §5 `prices`, issue #98)."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import Engine, func
from sqlmodel import Session, col, select

from lodestar.adapters.db.tables import AppState, PriceRow, Trade
from lodestar.domain.prices import Attempt, replaces

BEFORE_CLOSE = "before-close"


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

    def history(self, until: date) -> dict[int, list[StoredPrice]]:
        """Every price on or before `until`, per instrument, oldest first (net worth, #104)."""
        with Session(self._engine) as session:
            rows = session.exec(
                select(PriceRow).where(PriceRow.date <= until).order_by(col(PriceRow.date))
            ).all()
        history: dict[int, list[StoredPrice]] = {}
        for r in rows:
            history.setdefault(r.instrument_id, []).append(
                StoredPrice(r.date, Decimal(r.price), r.source)
            )
        return history

    def count(self, instrument_id: int) -> int:
        with Session(self._engine) as session:
            query = select(func.count()).where(PriceRow.instrument_id == instrument_id)
            return int(session.exec(query).one())

    def first_trade(self, instrument_id: int) -> date | None:
        with Session(self._engine) as session:
            query = select(func.min(Trade.date)).where(Trade.instrument_id == instrument_id)
            first: date | None = session.exec(query).one()
            return first

    def attempted_on(self, instrument_id: int) -> Attempt | None:
        """The last successful fetch attempt (app_state), if any. A plain date (written before
        the close mattered) counts as after the close."""
        with Session(self._engine) as session:
            row = session.get(AppState, _attempt_key(instrument_id))
        if row is None:
            return None
        day, _, phase = row.value.partition(" ")
        return Attempt(date.fromisoformat(day), phase != BEFORE_CLOSE)

    def mark_attempted(self, instrument_id: int, day: date, after_close: bool = True) -> None:
        key = _attempt_key(instrument_id)
        with Session(self._engine) as session:
            row = session.get(AppState, key) or AppState(key=key, value="")
            row.value = day.isoformat() if after_close else f"{day.isoformat()} {BEFORE_CLOSE}"
            session.add(row)
            session.commit()
