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
from lodestar.domain.buckets import Point
from lodestar.domain.ledger import LineInput
from lodestar.domain.money import quantize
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


# A bucket's value over time (#168): Piano's trajectory chart.


def bucket_value_on(
    day: date,
    lines: Iterable[LineInput],
    trades: Sequence[TradeLine],
    instruments: Mapping[int, Held],
    prices: Mapping[int, Sequence[Quote]],
    account_buckets: Mapping[str, str],
    bucket: str,
) -> tuple[Decimal, bool]:
    """The bucket's value at the end of `day`, as Portafoglio values it: the cash of its
    accounts plus its positions at the newest price on or before that day (at cost without
    one, flagged)."""
    mine = {a for a, b in account_buckets.items() if b == bucket}
    cash = Decimal(0)
    for line in lines:
        if line.date <= day:
            cash += line.amount if line.to_account in mine else Decimal(0)
            cash -= line.amount if line.from_account in mine else Decimal(0)
    held = {i: h for i, h in instruments.items() if h.bucket == bucket}
    quotes = {
        i: quote for i, history in prices.items() if (quote := quote_on(history, day)) is not None
    }
    open_ = positions([t for t in trades if t.date <= day and t.instrument_id in held], held,
                      quotes)  # fmt: skip
    total = cash + sum((p.value for p in open_), Decimal(0))
    return quantize(total), any(p.last_price is None for p in open_)


def trajectory_days(first_month: date, points: Sequence[Point], today: date) -> list[date]:
    """Each month end from `first_month` to the last trajectory point (or today), with today
    itself in place of the current month's end."""
    last = max([today, *(p.date for p in points)])
    days = []
    month = first_month.replace(day=1)
    while month <= last:
        end = _month_end(month)
        days.append(today if month <= today <= end else end)
        month = months_back(month, -1)
    return days
