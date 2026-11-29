"""What is held, at what cost and what value (design §5 `trades`, §8 Portafoglio, issue #100).

The average cost is the weighted average purchase price (prezzo medio di carico): a buy blends
its price in, a sell lowers the quantity and the cost in proportion and leaves the average as
it is. Fees and accrued interest are not part of the cost. Bonds count nominal and are priced
in % of nominal, so their value is nominal × price ÷ 100; ETFs are units × € price.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from lodestar.domain.instruments import AssetClass
from lodestar.domain.money import quantize
from lodestar.domain.prices import STEP

BOND = "govt_bond"
PERCENT_STEP = Decimal("0.0001")  # P/L % as a fraction: 0.0525 is 5.25%


@dataclass(frozen=True)
class TradeLine:
    date: date
    instrument_id: int
    side: str  # buy · sell
    quantity: Decimal  # bonds: nominal; ETFs: units
    price: Decimal  # bonds: % of nominal; ETFs: € per unit


@dataclass(frozen=True)
class Held:
    """What the position needs to know about its instrument."""

    name: str
    asset_class: AssetClass
    bucket: str


@dataclass(frozen=True)
class Quote:
    date: date
    price: Decimal


@dataclass(frozen=True)
class Position:
    instrument_id: int
    name: str
    asset_class: AssetClass
    bucket: str
    quantity: Decimal
    average_price: Decimal  # same unit as the price
    cost: Decimal  # € at average cost
    last_price: Quote | None  # None: no price yet, valued at cost
    value: Decimal  # €
    pnl: Decimal | None  # €; None without a price
    pnl_pct: Decimal | None  # fraction of cost; None without a price


@dataclass(frozen=True)
class Totals:
    cost: Decimal
    value: Decimal
    pnl: Decimal
    pnl_pct: Decimal | None  # None when nothing was paid


@dataclass(frozen=True)
class BucketTotals(Totals):
    bucket: str


def worth(quantity: Decimal, price: Decimal, asset_class: str) -> Decimal:
    """Unrounded € worth of a quantity at a price."""
    amount = quantity * price
    return amount / 100 if asset_class == BOND else amount


def _ratio(pnl: Decimal, cost: Decimal) -> Decimal | None:
    return (pnl / cost).quantize(PERCENT_STEP) if cost else None


def positions(
    trades: Iterable[TradeLine],
    instruments: Mapping[int, Held],
    prices: Mapping[int, Quote],
) -> list[Position]:
    """Open positions, in bucket then name order; fully sold ones are left out."""
    quantity: dict[int, Decimal] = {}
    cost: dict[int, Decimal] = {}  # in price units × quantity, unrounded
    for trade in sorted(trades, key=lambda t: t.date):
        held = quantity.get(trade.instrument_id, Decimal(0))
        paid = cost.get(trade.instrument_id, Decimal(0))
        if trade.side == "buy":
            held, paid = held + trade.quantity, paid + trade.quantity * trade.price
        else:
            # Selling more than is held can't come from a valid ledger; it closes the position.
            sold = min(trade.quantity, held)
            paid = paid - paid * sold / held if held else Decimal(0)
            held -= sold
        quantity[trade.instrument_id], cost[trade.instrument_id] = held, paid

    result = []
    for instrument_id, held in quantity.items():
        if held <= 0:
            continue
        info = instruments[instrument_id]
        average = cost[instrument_id] / held
        paid = quantize(worth(held, average, info.asset_class))
        quote = prices.get(instrument_id)
        value = quantize(worth(held, quote.price, info.asset_class)) if quote else paid
        pnl = value - paid if quote else None
        result.append(
            Position(
                instrument_id=instrument_id,
                name=info.name,
                asset_class=info.asset_class,
                bucket=info.bucket,
                quantity=held,
                average_price=average.quantize(STEP),
                cost=paid,
                last_price=quote,
                value=value,
                pnl=pnl,
                pnl_pct=_ratio(pnl, paid) if pnl is not None else None,
            )
        )
    return sorted(result, key=lambda p: (p.bucket, p.name))


def totals(held: Sequence[Position]) -> Totals:
    """Cost, value and P/L of some positions; an unpriced one counts at cost (P/L 0)."""
    cost = sum((p.cost for p in held), Decimal("0.00"))
    value = sum((p.value for p in held), Decimal("0.00"))
    return Totals(cost=cost, value=value, pnl=value - cost, pnl_pct=_ratio(value - cost, cost))


def bucket_totals(held: Sequence[Position]) -> list[BucketTotals]:
    """Totals per bucket holding something, in bucket order."""
    result = []
    for bucket in sorted({p.bucket for p in held}):
        part = totals([p for p in held if p.bucket == bucket])
        result.append(BucketTotals(part.cost, part.value, part.pnl, part.pnl_pct, bucket))
    return result
