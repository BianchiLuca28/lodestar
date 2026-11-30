"""Instruments and trades as the initial import produces them, and how trades meet the ledger:
each imported trade owns its lines, in place of the Sheet line that held its money (ADR 0023)."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from lodestar.domain.ledger import LineInput
from lodestar.domain.trades import (
    TradeCategories,
    TradeLines,
    TradeSpec,
    difference_line,
    trade_lines,
)

BOND_UNIT = Decimal(100)  # the spreadsheet counts bonds in units of 100 nominal


@dataclass(frozen=True)
class InstrumentInput:
    ticker: str
    isin: str
    name: str
    asset_class: str  # equity_etf · money_market_etf · govt_bond
    tax_rate: Decimal
    bucket: str


@dataclass(frozen=True)
class TradeInput:
    date: date
    ticker: str
    side: str  # buy · sell
    quantity: Decimal  # bonds: nominal; ETFs: units
    price: Decimal  # bonds: % of nominal; ETFs: € per unit
    fees: Decimal
    account: str


def link_trades(trades: Sequence[TradeInput], lines: Sequence[LineInput]) -> list[int | None]:
    """For each trade, the index of the Sheet line that held its money, or None.

    The spreadsheet records a purchase as one line leaving the broker account on the trade's day,
    often one line for several trades. So a buy matches the largest line out of the trade's
    account that day (not a transfer), a sell the largest line into it.
    """
    links: list[int | None] = []
    for trade in trades:
        side = "from_account" if trade.side == "buy" else "to_account"
        candidates = [
            i
            for i, line in enumerate(lines)
            if line.date == trade.date
            and getattr(line, side) == trade.account
            and (line.from_account is None or line.to_account is None)
        ]
        links.append(max(candidates, key=lambda i: lines[i].amount, default=None))
    return links


@dataclass(frozen=True)
class OwnedImport:
    """The import's ledger once its trades own their lines (ADR 0023)."""

    kept: list[int]  # indexes of the imported lines that stay as they are
    trade_lines: list[TradeLines]  # one per trade, in the trades' order
    differences: list[LineInput]  # what a replaced Sheet line held beyond its trades' lines
    without_line: list[int]  # trades no Sheet line held: their lines are new money movements


def own_imported(
    lines: Sequence[LineInput],
    trades: Sequence[TradeInput],
    links: Sequence[int | None],
    instruments: Sequence[InstrumentInput],
    categories: TradeCategories,
    difference_category: str,
) -> OwnedImport:
    """Each trade gets its own lines; the Sheet line that held them is dropped, and whatever
    it held beyond them becomes a difference line, so no balance moves."""
    by_ticker = {i.ticker: i for i in instruments}
    owned = [
        trade_lines(
            TradeSpec(t.date, 0, t.side, t.quantity, t.price, t.account, fees=t.fees),
            by_ticker[t.ticker].name,
            by_ticker[t.ticker].asset_class,
            categories,
        )
        for t in trades
    ]
    differences = []
    for link in sorted({link for link in links if link is not None}):
        held = [i for i, other in enumerate(links) if other == link]
        gap = difference_line(
            lines[link], trades[held[0]].account, [owned[i] for i in held], difference_category
        )
        if gap is not None:
            differences.append(gap)
    replaced = {link for link in links if link is not None}
    return OwnedImport(
        kept=[i for i in range(len(lines)) if i not in replaced],
        trade_lines=owned,
        differences=differences,
        without_line=[i for i, link in enumerate(links) if link is None],
    )
