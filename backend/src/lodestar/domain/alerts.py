"""Event alerts (design §8, #173): what in the plan needs action today, computed in code.

Each alert has a key that names its event (kind plus month, date, line or instrument), so the job
sends it once. The list of kinds is closed: nothing else is pushed, and nothing reacts to prices
(invariant 3). A rule in breach alerts once per month while it stays in breach.
"""

import datetime as dt
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from lodestar.domain.digest import OrderDue
from lodestar.domain.rules import RuleStatus

Kind = Literal["safety_valve", "contributions", "p3_order", "coupon", "maturity", "p4_review",
               "planned_expense", "rule_breach"]  # fmt: skip
KINDS: tuple[Kind, ...] = ("safety_valve", "contributions", "p3_order", "coupon", "maturity",
                           "p4_review", "planned_expense", "rule_breach")  # fmt: skip

COUPON_WINDOW_DAYS = 30  # older coupon lines are history, not news
MATURITY_WINDOW_DAYS = 30
PLANNED_WINDOW_DAYS = 60
# Rules with an alert of their own: their breach is not announced twice.
_OWN_ALERT = {"contributions", "safety_valve", "p4_review_threshold"}


@dataclass(frozen=True)
class CouponReceived:
    line_id: int
    date: dt.date
    amount: Decimal
    note: str | None


@dataclass(frozen=True)
class MaturitySoon:
    instrument_id: int
    name: str
    date: dt.date


@dataclass(frozen=True)
class PlannedSoon:
    """A planned expense still planned, with a date."""

    id: int
    name: str
    amount: Decimal
    expected: dt.date


@dataclass(frozen=True)
class Alert:
    kind: Kind
    key: str
    rule: RuleStatus | None = None
    what: str | None = None  # contributions: "transfer" or "plan"
    order: OrderDue | None = None
    coupon: CouponReceived | None = None
    maturity: MaturitySoon | None = None
    planned: PlannedSoon | None = None


def _rule(rules: Iterable[RuleStatus], kind: str) -> RuleStatus | None:
    return next((r for r in rules if r.kind == kind), None)


def alerts(
    today: date,
    rules: Sequence[RuleStatus],  # evaluated today
    order: OrderDue | None,  # the next quarterly P3 order, as Piano computes it
    coupons: Iterable[CouponReceived],
    maturities: Iterable[MaturitySoon],
    planned: Iterable[PlannedSoon],
    enabled: Mapping[str, bool] | None = None,  # kind → on; a kind missing is on
) -> list[Alert]:
    month = f"{today:%Y-%m}"
    found: list[Alert] = []

    valve = _rule(rules, "safety_valve")
    if valve is not None and valve.status == "warning":
        found.append(Alert("safety_valve", f"safety_valve:{month}", rule=valve))

    contributions = _rule(rules, "contributions")
    if contributions is not None:
        for what in ("transfer", "plan"):
            if f"{what}Missing" in contributions.notes:
                found.append(Alert("contributions", f"{what}_missing:{month}",
                                   rule=contributions, what=what))  # fmt: skip

    quarterly = _rule(rules, "quarterly_order")
    due = quarterly.dates.get("due") if quarterly is not None else None
    if quarterly is not None and quarterly.status == "warning" and due is not None:
        picked = order if order is not None and order.due == due else None
        found.append(Alert("p3_order", f"p3_order:{due.isoformat()}", rule=quarterly,
                           order=picked))  # fmt: skip

    p4 = _rule(rules, "p4_review_threshold")
    if p4 is not None and p4.status == "warning":
        above = p4.figures.get("above")
        found.append(Alert("p4_review", f"p4_review:{above}", rule=p4))

    for rule in rules:
        if rule.status == "breach" and rule.kind not in _OWN_ALERT:
            key = f"breach:{rule.kind}:{rule.subject or ''}:{month}"
            found.append(Alert("rule_breach", key, rule=rule))

    for c in coupons:
        if today - timedelta(days=COUPON_WINDOW_DAYS) <= c.date <= today:
            found.append(Alert("coupon", f"coupon:{c.line_id}", coupon=c))

    for m in maturities:
        if today <= m.date <= today + timedelta(days=MATURITY_WINDOW_DAYS):
            key = f"maturity:{m.instrument_id}:{m.date.isoformat()}"
            found.append(Alert("maturity", key, maturity=m))

    for p in planned:
        if p.expected <= today + timedelta(days=PLANNED_WINDOW_DAYS):
            key = f"planned:{p.id}:{p.expected.isoformat()}"
            found.append(Alert("planned_expense", key, planned=p))

    switches = enabled or {}
    return [a for a in found if switches.get(a.kind, True)]
