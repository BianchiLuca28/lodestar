"""Trades in SQLite (design §5 `trades`): read for positions (#100), recorded and deleted with
the ledger lines they own, in one database transaction (#102)."""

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
    transaction_id: int | None  # the cash line: written by the app, or linked
    fees_transaction_id: int | None
    taxes_transaction_id: int | None
    owns_lines: bool  # deleting the trade deletes its lines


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
        linked_transaction_id=None if row.owns_lines else row.transaction_id,
    )
    return StoredTrade(
        id=row.id,
        spec=spec,
        name=instrument.name,
        asset_class=instrument.asset_class,
        transaction_id=row.transaction_id,
        fees_transaction_id=row.fees_transaction_id,
        taxes_transaction_id=row.taxes_transaction_id,
        owns_lines=row.owns_lines,
    )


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
            row = session.get(Trade, trade_id)
            if row is None:
                raise NotFound(f"trade {trade_id} not found")
            instrument = session.get(Instrument, row.instrument_id)
            assert instrument is not None
            return _stored(row, instrument)

    def transaction(self, transaction_id: int) -> Transaction | None:
        with Session(self._engine) as session:
            return session.get(Transaction, transaction_id)

    def owned_lines(self) -> set[int]:
        """Ledger lines a trade wrote: they hold that trade's money, so none can be linked."""
        with Session(self._engine) as session:
            rows = session.exec(select(Trade).where(col(Trade.owns_lines))).all()
            return {
                i
                for r in rows
                for i in (r.transaction_id, r.fees_transaction_id, r.taxes_transaction_id)
                if i is not None
            }

    def record(self, spec: TradeSpec, lines: TradeLines) -> int:
        """The trade and the lines it writes, all or nothing. Returns the trade's id."""
        with Session(self._engine) as session:
            written = {
                name: new_row(line, "manual")
                for name, line in (
                    ("cash", lines.cash),
                    ("fees", lines.fees),
                    ("taxes", lines.taxes),
                )
                if line is not None
            }
            session.add_all(written.values())
            session.flush()
            row = Trade(
                date=spec.date,
                instrument_id=spec.instrument_id,
                side=spec.side,
                quantity=str(spec.quantity),
                price=str(spec.price),
                accrued_interest_cents=to_cents(spec.accrued_interest),
                fees_cents=to_cents(spec.fees),
                taxes_cents=to_cents(spec.taxes),
                account=spec.account,
                transaction_id=written["cash"].id
                if "cash" in written
                else spec.linked_transaction_id,
                fees_transaction_id=written["fees"].id if "fees" in written else None,
                taxes_transaction_id=written["taxes"].id if "taxes" in written else None,
                owns_lines=bool(written),
            )
            session.add(row)
            session.commit()
            assert row.id is not None
            return row.id

    def delete(self, trade_id: int) -> None:
        """The trade and the lines it owns; a linked or imported line stays in the ledger."""
        with Session(self._engine) as session:
            row = session.get(Trade, trade_id)
            if row is None:
                raise NotFound(f"trade {trade_id} not found")
            owned = (
                [
                    i
                    for i in (row.transaction_id, row.fees_transaction_id, row.taxes_transaction_id)
                    if i is not None
                ]
                if row.owns_lines
                else []
            )
            if (
                owned
                and session.exec(
                    select(BalanceCheck).where(
                        col(BalanceCheck.adjustment_transaction_id).in_(owned)
                    )
                ).first()
            ):
                raise Conflict(
                    "error.tradeLinkedToBalanceCheck",
                    "a line of this trade is used by a balance check",
                )
            session.delete(row)
            session.flush()
            for transaction_id in owned:
                line = session.get(Transaction, transaction_id)
                if line is not None:
                    session.delete(line)
            session.commit()
