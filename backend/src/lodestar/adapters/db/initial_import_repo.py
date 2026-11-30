"""Writes an initial import in one database transaction: all of it, or nothing."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Engine
from sqlmodel import Session

from lodestar.adapters.db.tables import Instrument, Trade
from lodestar.adapters.db.trades_repo import write_trade
from lodestar.adapters.db.transactions_repo import new_row
from lodestar.domain.ledger import LineInput
from lodestar.domain.portfolio import InstrumentInput, TradeInput
from lodestar.domain.trades import TradeLines, TradeSpec


@dataclass(frozen=True)
class Written:
    lines: int
    instruments: int
    trades: int


def write_import(
    engine: Engine,
    lines: Sequence[LineInput],
    created_at: Sequence[datetime | None],
    adjustments: Sequence[LineInput],
    instruments: Sequence[InstrumentInput],
    trades: Sequence[TradeInput],
    trade_lines: Sequence[TradeLines],
) -> Written:
    """`trade_lines[i]` are the lines trade i owns (ADR 0023)."""
    with Session(engine) as session:
        rows = [new_row(line, "import") for line in lines]
        for row, stamp in zip(rows, created_at, strict=False):
            if stamp is not None:  # the Form's timestamp; not edited since
                row.created_at = row.updated_at = stamp
        session.add_all(rows)
        session.add_all([new_row(line, "adjustment") for line in adjustments])
        by_ticker = {
            i.ticker: Instrument(
                ticker=i.ticker,
                isin=i.isin,
                name=i.name,
                asset_class=i.asset_class,
                tax_rate=str(i.tax_rate),
                bucket=i.bucket,
            )
            for i in instruments
        }
        session.add_all(by_ticker.values())
        session.flush()  # assigns ids for the trade foreign keys
        ids = {ticker: row.id for ticker, row in by_ticker.items() if row.id is not None}
        for trade, owned in zip(trades, trade_lines, strict=True):
            spec = TradeSpec(
                trade.date,
                ids[trade.ticker],
                trade.side,
                trade.quantity,
                trade.price,
                trade.account,
                fees=trade.fees,
            )
            trade_row = Trade(
                date=spec.date,
                instrument_id=spec.instrument_id,
                side=spec.side,
                quantity=str(spec.quantity),
                price=str(spec.price),
                account=spec.account,
            )
            write_trade(session, trade_row, spec, owned, "import")
        session.commit()
    trade_line_count = sum(len(t.all()) for t in trade_lines)
    total = len(lines) + len(adjustments) + trade_line_count
    return Written(total, len(instruments), len(trades))
