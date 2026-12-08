"""The monthly digest (design §8, #172): the plan's five numbers, the rules not ok and what is
due this month, all computed here. The plan agent only adds a short explanation of them.

The digest is built on the 1st (or the first start after it) and looks back at the month just
closed for what a month decides (contributions made, discretionary spending against the cap) and
at today for the rest.
"""

import datetime as dt
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from lodestar.domain.rules import RuleStatus

DueKind = Literal[
    "january_review", "planned", "coupon", "maturity", "p3_order", "transfer", "savings_plan"
]


@dataclass(frozen=True)
class OrderDue:
    """The quarterly P3 order, as Piano's "Prossimo ordine P3" card computes it."""

    due: date
    bond: str | None  # None: the switch instrument or no bond fits
    isin: str | None
    nominal: Decimal
    cost: Decimal


@dataclass(frozen=True)
class CouponDue:
    date: dt.date
    name: str
    net: Decimal


@dataclass(frozen=True)
class MaturityDue:
    date: dt.date
    name: str


@dataclass(frozen=True)
class PlannedDue:
    """A planned expense still planned (not done nor dropped)."""

    name: str
    amount: Decimal
    expected: date | None


@dataclass(frozen=True)
class Due:
    """One thing due this month."""

    kind: DueKind
    date: dt.date | None = None
    name: str | None = None
    amount: Decimal | None = None  # coupon net, planned amount, order's estimated cost
    isin: str | None = None
    nominal: Decimal | None = None
    overdue: bool = False  # its day has passed and it is still not done


@dataclass(frozen=True)
class Digest:
    month: date  # first day of the month it is sent in
    closed: date  # first day of the month it looks back at
    liquidity: RuleStatus | None  # (1) today
    transfer_done: bool | None  # (2) in the closed month; None: no contributions rule
    plan_done: bool | None  # (2) None: no savings plan
    net_worth: Decimal  # (3) today
    trajectory: RuleStatus | None  # (4) today
    discretionary: RuleStatus | None  # (5) the closed month
    attention: tuple[RuleStatus, ...]  # today's rules not ok, in rules.yaml order
    due: tuple[Due, ...]


def _first(rules: Iterable[RuleStatus], kind: str) -> RuleStatus | None:
    return next((r for r in rules if r.kind == kind), None)


def _done(rule: RuleStatus | None, what: str) -> bool | None:
    """Done on time or late counts as done; missing or still due does not."""
    if rule is None:
        return None
    notes = [n for n in rule.notes if n.startswith(what)]
    if not notes:
        return None
    return any(n in (f"{what}OnTime", f"{what}Late") for n in notes)


def first_of_month(day: date) -> date:
    return day.replace(day=1)


def previous_month(day: date) -> date:
    """The first day of the month before `day`'s."""
    return first_of_month(first_of_month(day) - timedelta(days=1))


def last_day_of_previous_month(day: date) -> date:
    return first_of_month(day) - timedelta(days=1)


def build_digest(
    today: date,
    closed: Sequence[RuleStatus],  # evaluated on the closed month's last day
    now: Sequence[RuleStatus],  # evaluated today
    net_worth: Decimal,
    due: Sequence[Due],
) -> Digest:
    contributions = _first(closed, "contributions")
    return Digest(
        month=first_of_month(today),
        closed=previous_month(today),
        liquidity=_first(now, "p1_range"),
        transfer_done=_done(contributions, "transfer"),
        plan_done=_done(contributions, "plan"),
        net_worth=net_worth,
        trajectory=_first(now, "trajectory"),
        discretionary=_first(closed, "discretionary_cap"),
        attention=tuple(r for r in now if r.status != "ok"),
        due=tuple(due),
    )


def _contributions_due(today: date, rule: RuleStatus) -> list[Due]:
    """This month's transfer and savings-plan purchase still not found in the ledger."""
    found = []
    for what, kind, day_key, amount_key in (
        ("transfer", "transfer", "by_day", "expected"),
        ("plan", "savings_plan", "plan_by_day", "plan_amount"),
    ):
        day, amount = rule.figures.get(day_key), rule.figures.get(amount_key)
        pending = {f"{what}Due", f"{what}Missing"} & set(rule.notes)
        if pending and day is not None:
            when = today.replace(day=int(day))
            found.append(Due(kind, when, amount=amount, overdue=when < today))  # type: ignore[arg-type]
    return found


def due_this_month(
    today: date,
    order: OrderDue | None,
    coupons: Iterable[CouponDue],
    maturities: Iterable[MaturityDue],
    planned: Iterable[PlannedDue],
    contributions: RuleStatus | None = None,  # today's: the transfer and plan not done yet
) -> list[Due]:
    """What falls in today's month, by date; planned expenses already overdue come too."""

    def this_month(day: date) -> bool:
        return (day.year, day.month) == (today.year, today.month)

    found: list[Due] = []
    for p in planned:
        if p.expected is not None and (this_month(p.expected) or p.expected < today):
            found.append(Due("planned", p.expected, p.name, p.amount))
    found += [Due("coupon", c.date, c.name, c.net) for c in coupons if this_month(c.date)]
    found += [Due("maturity", m.date, m.name) for m in maturities if this_month(m.date)]
    if order is not None and this_month(order.due):
        found.append(Due("p3_order", order.due, order.bond, order.cost, order.isin, order.nominal))
    if contributions is not None:
        found += _contributions_due(today, contributions)
    found.sort(key=lambda d: d.date or date.min)
    if today.month == 1:
        found.insert(0, Due("january_review"))
    return found
