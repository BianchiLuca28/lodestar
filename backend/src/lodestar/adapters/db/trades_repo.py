"""Trades in SQLite (design §5 `trades`): read for positions (#100); recorded, edited and deleted
together with the ledger lines they own, in one database transaction (#102, #122, ADR 0023)."""

from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import Engine
from sqlmodel import Session, col, select

from lodestar.adapters.db.tables import BalanceCheck, Instrument, Trade, Transaction
from lodestar.adapters.db.transactions_repo import new_row
from lodestar.domain.errors import Conflict, NotFound
from lodestar.domain.money import from_cents, to_cents
from lodestar.domain.positions import TradeLine
from lodestar.domain.trades import TradeLines, TradeSpec


@dataclass(frozen=True)
class StoredTrade:
    id: int
    spec: TradeSpec
    name: str  # the instrument's
    asset_class: str


def _line(row: Trade) -> TradeLine:
    return TradeLine(
        row.date, row.instrument_id, row.side, Decimal(row.quantity), Decimal(row.price)
    )


def _stored(row: Trade, instrument: Instrument) -> StoredTrade:
    assert row.id is not None
    spec = TradeSpec(
        date=row.date,
        instrument_id=row.instrument_id,
        side=row.side,
        quantity=Decimal(row.quantity),
        price=Decimal(row.price),
        account=row.account,
        accrued_interest=from_cents(row.accrued_interest_cents),
        fees=from_cents(row.fees_cents),
        taxes=from_cents(row.taxes_cents),
    )
    return StoredTrade(row.id, spec, instrument.name, instrument.asset_class)


def line_ids(row: Trade) -> list[int]:
    """The ledger lines a trade owns."""
    ids = (row.transaction_id, row.fees_transaction_id, row.taxes_transaction_id)
    return [i for i in ids if i is not None]


def write_trade(
    session: Session, row: Trade, spec: TradeSpec, lines: TradeLines, source: str
) -> None:
    """Sets the trade's fields and writes the lines it owns (not committed)."""
    written = {
        kind: new_row(line, source)
        for kind, line in (("cash", lines.cash), ("fees", lines.fees), ("taxes", lines.taxes))
        if line is not None
    }
    session.add_all(written.values())
    session.flush()
    row.date = spec.date
    row.instrument_id = spec.instrument_id
    row.side = spec.side
    row.quantity = str(spec.quantity)
    row.price = str(spec.price)
    row.accrued_interest_cents = to_cents(spec.accrued_interest)
    row.fees_cents = to_cents(spec.fees)
    row.taxes_cents = to_cents(spec.taxes)
    row.account = spec.account
    row.transaction_id = written["cash"].id
    row.fees_transaction_id = written["fees"].id if "fees" in written else None
    row.taxes_transaction_id = written["taxes"].id if "taxes" in written else None
    row.owns_lines = True
    session.add(row)


class TradeRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def all(self, excluding: int | None = None) -> list[TradeLine]:
        """Every trade (but `excluding`), oldest first; same-day trades as recorded."""
        with Session(self._engine) as session:
            query = select(Trade).order_by(col(Trade.date), col(Trade.id))
            if excluding is not None:
                query = query.where(Trade.id != excluding)
            return [_line(r) for r in session.exec(query).all()]

    def log(self) -> list[StoredTrade]:
        """Every trade, newest first."""
        with Session(self._engine) as session:
            rows = session.exec(
                select(Trade, Instrument)
                .join(Instrument, col(Instrument.id) == col(Trade.instrument_id))
                .order_by(col(Trade.date).desc(), col(Trade.id).desc())
            ).all()
            return [_stored(trade, instrument) for trade, instrument in rows]

    def get(self, trade_id: int) -> StoredTrade:
        with Session(self._engine) as session:
            row = self._row(session, trade_id)
            instrument = session.get(Instrument, row.instrument_id)
            assert instrument is not None
            return _stored(row, instrument)

    def record(self, spec: TradeSpec, lines: TradeLines) -> int:
        """The trade and its lines, all or nothing. Returns the trade's id."""
        with Session(self._engine) as session:
            row = Trade(
                date=spec.date,
                instrument_id=spec.instrument_id,
                side=spec.side,
                quantity=str(spec.quantity),
                price=str(spec.price),
                account=spec.account,
            )
            write_trade(session, row, spec, lines, "manual")
            session.commit()
            assert row.id is not None
            return row.id

    def update(self, trade_id: int, spec: TradeSpec, lines: TradeLines) -> None:
        """The trade's new fields; its old lines are replaced by the new ones, all or nothing."""
        with Session(self._engine) as session:
            row = self._row(session, trade_id)
            old = self._releasable(session, row)
            write_trade(session, row, spec, lines, "manual")
            session.flush()
            self._delete_lines(session, old)
            session.commit()

    def delete(self, trade_id: int) -> None:
        """The trade and the lines it owns."""
        with Session(self._engine) as session:
            row = self._row(session, trade_id)
            old = self._releasable(session, row)
            session.delete(row)
            session.flush()
            self._delete_lines(session, old)
            session.commit()

    @staticmethod
    def _row(session: Session, trade_id: int) -> Trade:
        row = session.get(Trade, trade_id)
        if row is None:
            raise NotFound(f"trade {trade_id} not found")
        return row

    @staticmethod
    def _releasable(session: Session, row: Trade) -> list[int]:
        """The trade's lines, once sure they can go: none is a balance check's adjustment,
        and the trade owns them (the one-time conversion has run, `make own-trades`)."""
        if not row.owns_lines:
            raise Conflict("error.tradeNotConverted", "run `make own-trades` once first")
        ids = line_ids(row)
        if session.exec(
            select(BalanceCheck).where(col(BalanceCheck.adjustment_transaction_id).in_(ids))
        ).first():
            raise Conflict(
                "error.tradeLinkedToBalanceCheck", "a line of this trade is used by a balance check"
            )
        return ids

    @staticmethod
    def _delete_lines(session: Session, ids: list[int]) -> None:
        for transaction_id in ids:
            line = session.get(Transaction, transaction_id)
            if line is not None:
                session.delete(line)
