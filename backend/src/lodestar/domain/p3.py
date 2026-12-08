"""Pillar 3's orders (issue #166, design §6.2, §6.3, ADR 0016): the cash waiting on the broker,
the quarterly order, maturities to reinvest, the house-date horizon and which bond to buy.

Everything here follows the plan's calendar and the user's instrument policy. Prices only turn
cash into a quantity; no price movement or yield ever changes which bond is picked (invariant 3).
"""

import datetime as dt
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from decimal import ROUND_FLOOR, Decimal
from typing import Literal

from lodestar.domain.money import quantize
from lodestar.domain.rules import RuleStatus, Status
from lodestar.domain.stats import months_back

PAR = Decimal(100)
MATURITY_WINDOW = dt.timedelta(days=365)  # maturities older than this are not checked any more


def country_of(isin: str) -> str:
    """A government bond's country, from its ISIN's prefix (IT, DE…)."""
    return isin[:2].upper()


def month_end(day: dt.date) -> dt.date:
    return months_back(day.replace(day=1), -1) - dt.timedelta(days=1)


@dataclass(frozen=True)
class P3Trade:
    """A trade of a P3 instrument, with the cash it moved on the broker."""

    id: int
    date: dt.date
    side: Literal["buy", "sell"]
    isin: str
    name: str
    quantity: Decimal  # bonds: nominal
    cash: Decimal  # buys: value + accrued interest + fees; sells: what was received
    maturity: dt.date | None  # bonds only

    @property
    def is_bond(self) -> bool:
        return self.maturity is not None


# P3 cash


@dataclass(frozen=True)
class Anchor:
    """P3 cash the user read on the broker at the end of a day; counted from there."""

    date: dt.date
    amount: Decimal


def p3_cash(
    transfers: Iterable[tuple[dt.date, Decimal]],  # the contributions' transfer route, from → to
    monthly_amount: Decimal,  # the contributions' transfer amount
    share: Decimal,  # P3's part of the monthly transfer (its monthly_contribution ÷ all)
    surplus_to_p3: Callable[[dt.date], bool],  # whether a surplus moved that day goes to P3
    coupons: Iterable[tuple[dt.date, Decimal]],
    trades: Iterable[P3Trade],
    today: dt.date,
    anchor: Anchor | None = None,
) -> Decimal:
    """P3 cash = its contributions + coupons + sales and redemptions − its orders.

    Each month the first transfers, up to the monthly amount, are split by `share` (this also
    halves correctly when the safety valve fires); anything above it is a surplus, all P3's
    when the surplus destination that day is P3."""
    start = anchor.date if anchor else None

    def counted(day: dt.date) -> bool:
        return (start is None or day > start) and day <= today

    total = anchor.amount if anchor else Decimal(0)
    sent: dict[dt.date, Decimal] = {}  # per month, the monthly transfer so far
    for day, amount in sorted(t for t in transfers if counted(t[0])):
        month = day.replace(day=1)
        regular = min(amount, max(monthly_amount - sent.get(month, Decimal(0)), Decimal(0)))
        sent[month] = sent.get(month, Decimal(0)) + regular
        total += regular * share
        if amount > regular and surplus_to_p3(day):
            total += amount - regular
    total += sum((a for d, a in coupons if counted(d)), Decimal(0))
    for trade in trades:
        if counted(trade.date):
            total += trade.cash if trade.side == "sell" else -trade.cash
    return quantize(total)


# Maturities and reinvestments


@dataclass(frozen=True)
class Maturity:
    isin: str
    name: str
    date: dt.date
    deadline: dt.date  # reinvest by
    reinvested_by: P3Trade | None  # the same-country buy that reinvested it, if any

    @property
    def country(self) -> str:
        return country_of(self.isin)


def maturities(trades: Sequence[P3Trade], today: dt.date, within_days: int) -> list[Maturity]:
    """P3 bonds held that matured in the last year, oldest first, each with its reinvestment:
    the first buy of a same-country bond after it matured."""
    held = {t.isin: t for t in trades if t.is_bond and t.side == "buy"}
    result: list[Maturity] = []
    for isin, trade in held.items():
        day = trade.maturity
        if day is None or not (today - MATURITY_WINDOW <= day <= today):
            continue
        after = [
            t for t in trades
            if t.side == "buy" and t.is_bond and t.date >= day
            and country_of(t.isin) == country_of(isin) and t.isin != isin
        ]  # fmt: skip
        first = min(after, key=lambda t: (t.date, t.id), default=None)
        result.append(Maturity(isin, trade.name, day, day + dt.timedelta(days=within_days), first))
    return sorted(result, key=lambda m: m.date)


def reinvestment_ids(found: Iterable[Maturity]) -> set[int]:
    """Buys that reinvested a maturity on time: they don't take a turn in the alternation."""
    return {m.reinvested_by.id for m in found if m.reinvested_by and m.reinvested_by.date
            <= m.deadline}  # fmt: skip


def maturity_reinvestment(found: Sequence[Maturity], today: dt.date) -> RuleStatus:
    """The latest P3 maturity: reinvested in time (ok), still in its window or reinvested late
    (warning), not reinvested after its window (breach)."""
    if not found:
        return RuleStatus("maturity_reinvestment", "ok", notes=("noMaturity",))
    last = found[-1]
    dates = {"maturity": last.date, "deadline": last.deadline}
    status: Status
    if last.reinvested_by is None:
        status, note = (("warning", "reinvestDue") if today <= last.deadline
                        else ("breach", "reinvestMissing"))  # fmt: skip
    elif last.reinvested_by.date <= last.deadline:
        status, note = "ok", "reinvested"
    else:
        status, note = "warning", "reinvestedLate"
    if last.reinvested_by is not None:
        dates["reinvested"] = last.reinvested_by.date
    return RuleStatus("maturity_reinvestment", status, subject=last.name, notes=(note,),
                      dates=dates)  # fmt: skip


def pending_country(found: Sequence[Maturity]) -> str | None:
    """The country of the latest maturity not reinvested yet: its money goes there."""
    waiting = [m for m in found if m.reinvested_by is None]
    return waiting[-1].country if waiting else None


# The quarterly order


def quarterly_order(today: dt.date, months: Sequence[int], orders: Sequence[dt.date]) -> RuleStatus:
    """Due in the order months: placed (ok), still due this month (warning); an order month that
    ended without one is a breach until an order is placed or the next order month starts."""
    this_month = today.replace(day=1)

    def since(start: dt.date) -> bool:
        return any(start <= d <= today for d in orders)

    if today.month in months:
        if since(this_month):
            return RuleStatus("quarterly_order", "ok", notes=("orderPlaced",),
                              dates={"due": month_end(today)})  # fmt: skip
        return RuleStatus("quarterly_order", "warning", notes=("orderDue",),
                          dates={"due": month_end(today)})  # fmt: skip
    last = next(months_back(this_month, n) for n in range(1, 13)
                if months_back(this_month, n).month in months)  # fmt: skip
    if not since(last):
        return RuleStatus("quarterly_order", "breach", notes=("orderMissed",),
                          dates={"due": month_end(last)})  # fmt: skip
    following = next(months_back(this_month, -n) for n in range(1, 13)
                     if months_back(this_month, -n).month in months)  # fmt: skip
    return RuleStatus("quarterly_order", "ok", notes=("orderNext",),
                      dates={"due": month_end(following)})  # fmt: skip


# The house-date horizon


def switch_date(house_date: dt.date, months_before: int) -> dt.date:
    """From this day new P3 money goes to the switch instrument instead of bonds."""
    first = months_back(house_date.replace(day=1), months_before)
    return first.replace(day=min(house_date.day, month_end(first).day))


@dataclass(frozen=True)
class HeldBond:
    isin: str
    name: str
    maturity: dt.date


def held_bonds(trades: Iterable[P3Trade], today: dt.date) -> list[HeldBond]:
    """P3 bonds with nominal still held and not matured."""
    nominal: dict[str, Decimal] = {}
    known: dict[str, P3Trade] = {}
    for t in trades:
        if t.is_bond:
            nominal[t.isin] = nominal.get(t.isin, Decimal(0)) + (
                t.quantity if t.side == "buy" else -t.quantity
            )
            known[t.isin] = t
    return [
        HeldBond(isin, known[isin].name, known[isin].maturity)  # type: ignore[arg-type]
        for isin, q in nominal.items()
        if q > 0 and (known[isin].maturity or today) > today
    ]


def p3_horizon(
    held: Sequence[HeldBond],
    house_date: dt.date,
    months_before: int,
    switch_to: str,
    today: dt.date,
) -> RuleStatus:
    """A P3 bond maturing after the expected house date is a breach. From `months_before` the
    house date, new money goes to `switch_to`."""
    switch = switch_date(house_date, months_before)
    dates = {"house": house_date, "switch": switch}
    late = sorted((b for b in held if b.maturity > house_date), key=lambda b: b.maturity)
    if late:
        dates["maturity"] = late[-1].maturity
        return RuleStatus("p3_horizon", "breach", subject=late[-1].name,
                          notes=("bondAfterHouse",), dates=dates)  # fmt: skip
    note = "switchNow" if today >= switch else "bondsUntilSwitch"
    return RuleStatus("p3_horizon", "ok", subject=switch_to, notes=(note,), dates=dates)


# Which bond to buy (ADR 0016)


@dataclass(frozen=True)
class PairItem:
    country: str
    name: str
    isin: str
    maturity: dt.date
    lot: Decimal | None  # whole lots of nominal (BTPs: 1000); None: whole euros


Reason = Literal["first", "alternation", "reinvestment", "switch", "none"]


@dataclass(frozen=True)
class Pick:
    reason: Reason
    item: PairItem | None  # None: the switch instrument or nothing to buy
    cash: Decimal
    price: Decimal  # % of nominal used for the estimate
    price_known: bool  # False: estimated at par
    nominal: Decimal  # what to buy, in whole lots
    cost: Decimal  # estimated, at `price`
    remainder: Decimal  # waits for the next quarter


def last_order_country(trades: Iterable[P3Trade], skip: set[int]) -> str | None:
    """The country of the last P3 bond order, reinvestments on time left out."""
    orders = [t for t in trades if t.side == "buy" and t.is_bond and t.id not in skip]
    last = max(orders, key=lambda t: (t.date, t.id), default=None)
    return country_of(last.isin) if last else None


def pick(
    cash: Decimal,
    pair: Sequence[PairItem],
    house_date: dt.date,
    switched: bool,  # under the horizon: new money to the switch instrument
    last_country: str | None,
    reinvest_country: str | None,
    prices: Callable[[str], Decimal | None],  # last known price by ISIN, % of nominal
) -> Pick:
    """The furthest bond of the alternation pair maturing on or before the house date, in the
    country after the last order's (or the matured bond's, to reinvest it); whole lots, the
    remainder waits. The price only turns cash into nominal: it never changes the bond."""
    cash = quantize(cash)
    if switched:
        return Pick("switch", None, cash, PAR, False, Decimal(0), cash, Decimal("0.00"))
    eligible = [p for p in pair if p.maturity <= house_date]
    countries = list(dict.fromkeys(p.country for p in eligible))
    if not countries:
        return Pick("none", None, cash, PAR, False, Decimal(0), Decimal("0.00"), cash)
    reason: Reason
    if reinvest_country in countries:
        country, reason = reinvest_country, "reinvestment"
    elif last_country in countries:
        country = countries[(countries.index(last_country) + 1) % len(countries)]
        reason = "alternation"
    else:
        country, reason = countries[0], "first"
    item = max((p for p in eligible if p.country == country), key=lambda p: p.maturity)
    known = prices(item.isin)
    price = known if known is not None else PAR
    lot = item.lot or Decimal(1)
    lots = (cash * PAR / (lot * price)).to_integral_value(rounding=ROUND_FLOOR) if cash > 0 else 0
    nominal = Decimal(lots) * lot
    cost = quantize(nominal * price / PAR)
    return Pick(reason, item, cash, price, known is not None, nominal, cost, quantize(cash - cost))
