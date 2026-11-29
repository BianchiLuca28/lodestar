"""Trades in SQLite (design §5 `trades`), read for positions (issue #100)."""

from decimal import Decimal

from sqlalchemy import Engine
from sqlmodel import Session, col, select

from lodestar.adapters.db.tables import Trade
from lodestar.domain.positions import TradeLine


class TradeRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def all(self) -> list[TradeLine]:
        """Every trade, oldest first; same-day trades in the order they were recorded."""
        with Session(self._engine) as session:
            rows = session.exec(select(Trade).order_by(col(Trade.date), col(Trade.id))).all()
            return [
                TradeLine(r.date, r.instrument_id, r.side, Decimal(r.quantity), Decimal(r.price))
                for r in rows
            ]
