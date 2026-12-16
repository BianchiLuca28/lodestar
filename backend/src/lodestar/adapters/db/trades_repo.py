"""Trades in SQLite (design §5 `trades`): read for positions (#100); recorded, edited and deleted
together with the ledger lines they own, in one database transaction (#102, #122, ADR 0023)."""

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import Engine
from sqlmodel import Session, col, select

from lodestar.adapters.db.drafts_repo import claim
from lodestar.adapters.db.tables import BalanceCheck, Draft, Instrument, Trade, Transaction
from lodestar.adapters.db.transactions_repo import edit_row, new_row
from lodestar.domain.drafts import ensure_pending
from lodestar.domain.errors import Conflict, NotFound
from lodestar.domain.ledger import LineInput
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


KINDS = ("cash", "fees", "taxes")


def _set_fields(row: Trade, spec: TradeSpec, ids: dict[str, int | None]) -> None:
    row.date = spec.date
    row.instrument_id = spec.instrument_id
    row.side = spec.side
    row.quantity = str(spec.quantity)
    row.price = str(spec.price)
    row.accrued_interest_cents = to_cents(spec.accrued_interest)
    row.fees_cents = to_cents(spec.fees)
    row.taxes_cents = to_cents(spec.taxes)
    row.account = spec.account
    row.transaction_id = ids["cash"]
    row.fees_transaction_id = ids["fees"]
    row.taxes_transaction_id = ids["taxes"]


def _by_kind(lines: TradeLines) -> dict[str, LineInput | None]:
    return {"cash": lines.cash, "fees": lines.fees, "taxes": lines.taxes}


def write_trade(
    session: Session, row: Trade, spec: TradeSpec, lines: TradeLines, source: str
) -> None:
    """Sets the trade's fields and writes new lines for it (not committed)."""
    written = {k: new_row(line, source) for k, line in _by_kind(lines).items() if line is not None}
    session.add_all(written.values())
    session.flush()
    _set_fields(row, spec, {k: written[k].id if k in written else None for k in KINDS})
    session.add(row)


def rewrite_trade(session: Session, row: Trade, spec: TradeSpec, lines: TradeLines) -> None:
    """An edited trade: its lines change in place (same id, same creation date); a fees or
    taxes line is added or removed only when that amount appears or goes (not committed)."""
    current = {
        "cash": row.transaction_id,
        "fees": row.fees_transaction_id,
        "taxes": row.taxes_transaction_id,
    }
    ids: dict[str, int | None] = {}
    gone: list[Transaction] = []
    for kind, line in _by_kind(lines).items():
        old = session.get(Transaction, current[kind]) if current[kind] is not None else None
        if line is None:
            if old is not None:
                gone.append(old)
            ids[kind] = None
        elif old is not None:
            edit_row(old, line)
            session.add(old)
            ids[kind] = old.id
        else:
            new = new_row(line, "manual")
            session.add(new)
            session.flush()
            ids[kind] = new.id
    _set_fields(row, spec, ids)
    session.add(row)
    session.flush()  # the trade lets go of the lines that go
    for old in gone:
        session.delete(old)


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

    def record(self, spec: TradeSpec, lines: TradeLines, draft_id: int | None = None) -> int:
        """The trade and its lines, all or nothing. Returns the trade's id. With `draft_id`, the
        trade proposal it records is approved in the same transaction (#139)."""
        with Session(self._engine) as session:
            source = "manual"
            if draft_id is not None:
                draft = session.get(Draft, draft_id)
                if draft is None:
                    raise NotFound(f"draft {draft_id} not found")
                ensure_pending(draft.status)
                claim(session, draft)  # an Inbox and a Telegram approval never both record it
                if draft.proposal is None:
                    raise Conflict("error.notATradeProposal", "the draft proposes no trade")
                draft.status, draft.decided_at = "approved", datetime.now(UTC)
                draft.suggestion = None
                session.add(draft)
                source = draft.source
            row = Trade(
                date=spec.date,
                instrument_id=spec.instrument_id,
                side=spec.side,
                quantity=str(spec.quantity),
                price=str(spec.price),
                account=spec.account,
            )
            write_trade(session, row, spec, lines, source)
            session.commit()
            assert row.id is not None
            return row.id

    def update(self, trade_id: int, spec: TradeSpec, lines: TradeLines) -> None:
        """The trade's new fields and its lines rewritten in place, all or nothing."""
        with Session(self._engine) as session:
            row = self._row(session, trade_id)
            self._releasable(session, row)
            rewrite_trade(session, row, spec, lines)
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
        """The trade's lines, once sure they can go: none is a balance check's adjustment."""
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
