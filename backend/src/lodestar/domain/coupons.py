"""The bond calendar: when each held bond matures and its coupons over the next 12 months,
gross and net (design §8 Portafoglio, issue #103, CONTEXT.md → Coupon, Coupon kind).

A forecast, not a record: a coupon received is a ledger line, entered like any other income.
Gross = nominal × the yearly rate of that coupon ÷ payments per year; net = gross minus the
instrument's tax (12.5% for government bonds), both to the cent. A step-up coupon takes the
rate of its period (`coupon_rate_on`); a zero-coupon bond pays none; a bond whose coupon kind
isn't filled in yet is listed apart, to complete.
"""

import calendar as cal
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from lodestar.domain.instruments import InstrumentSpec, coupon_rate_on
from lodestar.domain.money import quantize
from lodestar.domain.trades import TradeSpec

ZERO = Decimal("0")


@dataclass(frozen=True)
class Bond:
    instrument_id: int
    spec: InstrumentSpec
    tax_rate: Decimal


@dataclass(frozen=True)
class Holding:
    """The nominal of one bond held on one account."""

    instrument_id: int
    account: str
    nominal: Decimal


@dataclass(frozen=True)
class Coupon:
    date: date
    instrument_id: int
    name: str
    nominal: Decimal
    rate: Decimal  # yearly, for this coupon
    gross: Decimal
    net: Decimal


@dataclass(frozen=True)
class Maturity:
    instrument_id: int
    name: str
    date: date
    days_left: int  # negative once matured
    matured: bool  # still held after its maturity: the redemption is to record
    holdings: tuple[Holding, ...]  # by account


@dataclass(frozen=True)
class Incomplete:
    """A held bond whose coupon kind isn't filled in yet."""

    instrument_id: int
    name: str


@dataclass(frozen=True)
class BondCalendar:
    coupons: tuple[Coupon, ...]  # by date
    maturities: tuple[Maturity, ...]  # by date
    incomplete: tuple[Incomplete, ...]  # by name
    gross_total: Decimal  # the coupons over the next 12 months
    net_total: Decimal


def held_by_account(trades: Iterable[TradeSpec]) -> list[Holding]:
    """What each account holds of each instrument now, from its trades; nothing left, left out."""
    held: defaultdict[tuple[int, str], Decimal] = defaultdict(lambda: ZERO)
    for trade in trades:
        sign = 1 if trade.side == "buy" else -1
        held[(trade.instrument_id, trade.account)] += sign * trade.quantity
    return [
        Holding(instrument_id, account, nominal)
        for (instrument_id, account), nominal in sorted(held.items())
        if nominal > 0
    ]


def _on(year: int, month_day: str) -> date:
    """MM-DD in `year`; 29 February falls on the 28th outside leap years."""
    month, day = (int(part) for part in month_day.split("-"))
    return date(year, month, min(day, cal.monthrange(year, month)[1]))


def _a_year_after(day: date) -> date:
    return _on(day.year + 1, f"{day.month:02d}-{day.day:02d}")


def coupon_days(month_days: Sequence[str], today: date, maturity: date) -> list[date]:
    """The coupon dates from today (included) to a year later (excluded), up to the maturity
    (included: the last coupon is paid with the redemption)."""
    end = _a_year_after(today)
    days = {_on(year, md) for year in (today.year, today.year + 1) for md in month_days}
    return sorted(d for d in days if today <= d < end and d <= maturity)


def bond_calendar(bonds: Iterable[Bond], holdings: Iterable[Holding], today: date) -> BondCalendar:
    by_bond: defaultdict[int, list[Holding]] = defaultdict(list)
    for holding in holdings:
        by_bond[holding.instrument_id].append(holding)

    coupons: list[Coupon] = []
    maturities: list[Maturity] = []
    incomplete: list[Incomplete] = []
    for bond in bonds:
        spec, held = bond.spec, by_bond.get(bond.instrument_id)
        if not held or spec.maturity is None:
            continue
        nominal = sum((h.nominal for h in held), ZERO)
        maturities.append(
            Maturity(
                instrument_id=bond.instrument_id,
                name=spec.name,
                date=spec.maturity,
                days_left=(spec.maturity - today).days,
                matured=spec.maturity < today,
                holdings=tuple(sorted(held, key=lambda h: h.account)),
            )
        )
        if spec.coupon_kind is None:
            incomplete.append(Incomplete(bond.instrument_id, spec.name))
            continue
        for day in coupon_days(spec.coupon_dates, today, spec.maturity):
            rate = coupon_rate_on(spec, day)
            if rate is None:
                continue
            gross = quantize(nominal * rate / len(spec.coupon_dates))
            net = gross - quantize(gross * bond.tax_rate)
            coupons.append(Coupon(day, bond.instrument_id, spec.name, nominal, rate, gross, net))

    coupons.sort(key=lambda c: (c.date, c.name))
    maturities.sort(key=lambda m: (m.date, m.name))
    incomplete.sort(key=lambda i: i.name)
    return BondCalendar(
        coupons=tuple(coupons),
        maturities=tuple(maturities),
        incomplete=tuple(incomplete),
        gross_total=sum((c.gross for c in coupons), ZERO),
        net_total=sum((c.net for c in coupons), ZERO),
    )
