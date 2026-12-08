"""The plan's rules checked by code (issue #164, design §6.2, ADR 0006).

Each check takes the numbers it needs and returns ok, warning or breach with those numbers, so
the Piano page and the plan agent show and explain them; nothing here is computed by a model.
A check without the data it needs is `not_evaluated`, with the reason.

Statuses (the user's decision, 08/12/2026):
- discretionary cap: ok up to 90% of the cap, warning up to the cap, breach over it;
- liquidity range: breach below the minimum (the safety valve), warning above the maximum
  (a surplus to move);
- savings rate: warning when last month saved less than the target, never a breach (the plan
  expects months from 20% to 70%);
- emergency fund: breach when it covers fewer months of spending than required;
- never touch: warning on any money leaving those buckets this month;
- P4 review threshold: warning once crossed, to decide on the next step; P4's value is never
  shown (the plan says not to look at it);
- trajectory: warning when more than `warning_below` under the projection.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Literal

from lodestar.domain.buckets import Point, projection
from lodestar.domain.ledger import LineInput
from lodestar.domain.money import quantize

Status = Literal["ok", "warning", "breach", "not_evaluated"]
WARN_AT = Decimal("0.9")  # of the discretionary cap


@dataclass(frozen=True)
class RuleStatus:
    kind: str
    status: Status
    plan_section: tuple[str, ...] = ()
    figures: dict[str, Decimal | None] = field(default_factory=dict)  # the numbers behind it
    subject: str | None = None  # the account or bucket checked
    period: str | None = None  # the month it is about, YYYY-MM, when not the current one
    reason: str | None = None  # why not evaluated: a key the UI translates (notCheckedYet…)


def unknown(kind: str, reason: str, subject: str | None = None) -> RuleStatus:
    return RuleStatus(kind, "not_evaluated", subject=subject, reason=reason)


def discretionary_cap(spent: Decimal, limit: Decimal) -> RuleStatus:
    status: Status = "ok"
    if spent > limit:
        status = "breach"
    elif spent > limit * WARN_AT:
        status = "warning"
    return RuleStatus("discretionary_cap", status,
                      figures={"spent": quantize(spent), "limit": quantize(limit)})  # fmt: skip


def p1_range(account: str, balance: Decimal, low: Decimal, high: Decimal) -> RuleStatus:
    status: Status = "breach" if balance < low else "warning" if balance > high else "ok"
    figures: dict[str, Decimal | None] = {
        "balance": quantize(balance), "min": quantize(low), "max": quantize(high)
    }  # fmt: skip
    return RuleStatus("p1_range", status, figures=figures, subject=account)


def savings_rate(rate: Decimal | None, target: Decimal, month: date) -> RuleStatus:
    if rate is None:
        return unknown("savings_rate", "noIncomeLastMonth")
    return RuleStatus("savings_rate", "warning" if rate < target else "ok",
                      figures={"rate": rate, "min": target}, period=f"{month:%Y-%m}")  # fmt: skip


def emergency_fund(
    bucket: str, value: Decimal, monthly_spending: Decimal | None, months: int
) -> RuleStatus:
    if not monthly_spending:
        return unknown("emergency_fund", "noSpendingYet", bucket)
    needed = quantize(monthly_spending * months)
    figures: dict[str, Decimal | None] = {
        "value": quantize(value), "needed": needed,
        "monthly_spending": quantize(monthly_spending), "months": Decimal(months),
    }  # fmt: skip
    return RuleStatus("emergency_fund", "breach" if value < needed else "ok",
                      figures=figures, subject=bucket)  # fmt: skip


def never_touch(buckets: Sequence[str], outflows: Mapping[str, Decimal]) -> RuleStatus:
    figures: dict[str, Decimal | None] = {
        b: quantize(outflows.get(b, Decimal(0))) for b in buckets
    }  # fmt: skip
    touched = any(value for value in figures.values())
    return RuleStatus("never_touch", "warning" if touched else "ok", figures=figures)


def p4_review_threshold(bucket: str, value: Decimal, above: Decimal) -> RuleStatus:
    """Only the threshold is shown: never the bucket's value."""
    return RuleStatus("p4_review_threshold", "warning" if value > above else "ok",
                      figures={"above": quantize(above)}, subject=bucket)  # fmt: skip


def trajectory(
    bucket: str, value: Decimal, points: Sequence[Point], warning_below: Decimal, today: date
) -> RuleStatus:
    projected = projection(points, today)
    if projected is None:
        return unknown("trajectory", "noTrajectoryPoint", bucket)
    figures: dict[str, Decimal | None] = {
        "value": quantize(value), "projected": projected,
        "warning_below": quantize(warning_below), "gap": quantize(value - projected),
    }  # fmt: skip
    status: Status = "warning" if value < projected - warning_below else "ok"
    return RuleStatus("trajectory", status, figures=figures, subject=bucket)


@dataclass(frozen=True)
class Sale:
    """A sale of an instrument, as money leaving its bucket."""

    date: date
    bucket: str
    value: Decimal


def bucket_outflows(
    lines: Iterable[LineInput],
    sales: Iterable[Sale],
    account_buckets: Mapping[str, str],
    today: date,
) -> dict[str, Decimal]:
    """Money that left each bucket this month: lines out of its accounts, and sales of its
    instruments. Buckets with none are left out."""
    start = today.replace(day=1)
    result: dict[str, Decimal] = {}

    def add(bucket: str, amount: Decimal) -> None:
        result[bucket] = quantize(result.get(bucket, Decimal(0)) + amount)

    for line in lines:
        bucket = account_buckets.get(line.from_account or "")
        if bucket and start <= line.date <= today:
            add(bucket, line.amount)
    for sale in sales:
        if start <= sale.date <= today:
            add(sale.bucket, sale.value)
    return result
