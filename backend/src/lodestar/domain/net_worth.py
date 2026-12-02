"""Net worth at each month end: cash from the ledger plus the positions held then
(issue #104, design §8 Panoramica, CONTEXT.md → Net worth).

A position counts from the month of its first buy, at the newest price on or before the month
end (a gap in prices keeps the last one). With no price yet it is valued at its average cost
and flagged, so the chart can say so. A trade's cash already sits in the ledger (ADR 0023): a
purchase moves money from cash to positions without changing the total, apart from the price.
"""

from bisect import bisect_right
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from lodestar.domain.balances import NetWorthPoint
from lodestar.domain.positions import Held, Quote, TradeLine, positions
from lodestar.domain.stats import months_back


@dataclass(frozen=True)
class BucketWorth:
    """What the positions of one bucket were worth at a month end."""

    bucket: str
    value: Decimal
    at_cost: bool  # some position had no price yet and is valued at its purchase price


@dataclass(frozen=True)
class WorthPoint:
    month: date  # its first day; the values are at the month's end
    cash: Decimal
    positions: tuple[BucketWorth, ...]  # by bucket; only buckets holding something

    @property
    def total(self) -> Decimal:
        return self.cash + sum((b.value for b in self.positions), Decimal(0))


def quote_on(history: Sequence[Quote], day: date) -> Quote | None:
    """The newest price on or before `day`; `history` is oldest first."""
    index = bisect_right([q.date for q in history], day)
    return history[index - 1] if index else None


def _month_end(month: date) -> date:
    return months_back(month, -1) - timedelta(days=1)


def net_worth_by_month(
    cash: Iterable[NetWorthPoint],
    trades: Sequence[TradeLine],
    instruments: Mapping[int, Held],
    prices: Mapping[int, Sequence[Quote]],
) -> list[WorthPoint]:
    """Each cash point with the positions held at its month end, valued then."""
    points = []
    for point in cash:
        end = _month_end(point.month)
        held = [t for t in trades if t.date <= end]
        quotes = {
            instrument_id: quote
            for instrument_id, history in prices.items()
            if (quote := quote_on(history, end)) is not None
        }
        by_bucket: dict[str, BucketWorth] = {}
        for position in positions(held, instruments, quotes):
            before = by_bucket.get(position.bucket)
            by_bucket[position.bucket] = BucketWorth(
                bucket=position.bucket,
                value=(before.value if before else Decimal(0)) + position.value,
                at_cost=(before is not None and before.at_cost) or position.last_price is None,
            )
        points.append(
            WorthPoint(point.month, point.value, tuple(by_bucket[b] for b in sorted(by_bucket)))
        )
    return points
