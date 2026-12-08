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
from datetime import date, timedelta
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
    notes: tuple[str, ...] = ()  # what the numbers mean, as keys the UI translates (#165)
    dates: dict[str, date] = field(default_factory=dict)  # the days behind it (#166)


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


# The monthly calendar (#165): this month's contributions, the safety valve, the surplus.

_RANK: dict[Status, int] = {"not_evaluated": -1, "ok": 0, "warning": 1, "breach": 2}


def _worst(statuses: Iterable[Status]) -> Status:
    return max(statuses, key=_RANK.__getitem__, default="ok")


def lowest_balance(
    account: str,
    opening: Decimal,
    lines: Iterable[LineInput],
    start: date,
    end: date,
    from_opening: bool = True,
) -> Decimal | None:
    """The account's lowest end-of-day balance from `start` to `end`, starting from `opening`
    (its balance the evening before `start`). Without `from_opening` (an account that enters
    the ledger in this period) the opening itself does not count, and with no lines either
    there is no balance: None."""
    changes: dict[date, Decimal] = {}
    for line in lines:
        if start <= line.date <= end and account in (line.from_account, line.to_account):
            change = (line.amount if line.to_account == account else Decimal(0)) - (
                line.amount if line.from_account == account else Decimal(0)
            )
            changes[line.date] = changes.get(line.date, Decimal(0)) + change
    balance = opening
    low = opening if from_opening else None
    for day in sorted(changes):
        balance += changes[day]
        low = balance if low is None else min(low, balance)
    return None if low is None else quantize(low)


def _deadline(done: Sequence[date], by_day: int, today: date, what: str) -> tuple[Status, str]:
    """Whether something due by a day of this month was done: on time, late, due or missing."""
    if not done:
        return ("warning", f"{what}Due") if today.day <= by_day else ("breach", f"{what}Missing")
    return ("warning", f"{what}Late") if min(done).day > by_day else ("ok", f"{what}OnTime")


@dataclass(frozen=True)
class PlanDue:
    """The savings plan's purchase due this month."""

    amount: Decimal
    by_day: int
    bought: Sequence[date]  # this month's purchases of its instrument


def contributions(
    today: date,
    paid: Sequence[tuple[date, Decimal]],  # this month's transfers from → to
    expected: Decimal,
    by_day: int,
    reduced: bool,  # the safety valve fired last month
    plan: PlanDue | None,
) -> RuleStatus:
    notes = ["transferReduced"] if reduced else []
    status, note = _deadline([d for d, _ in paid], by_day, today, "transfer")
    statuses = [status]
    total = quantize(sum((a for _, a in paid), Decimal(0))) if paid else None
    if status != "ok" or total is None or total >= expected:
        notes.append(note)
    if total is not None and total < expected:
        notes.append("transferShort")
        statuses.append("warning")
    figures: dict[str, Decimal | None] = {
        "expected": quantize(expected), "paid": total, "by_day": Decimal(by_day)
    }  # fmt: skip
    if plan is not None:
        plan_status, plan_note = _deadline(plan.bought, plan.by_day, today, "plan")
        statuses.append(plan_status)
        notes.append(plan_note)
        figures |= {"plan_amount": quantize(plan.amount), "plan_by_day": Decimal(plan.by_day)}
    return RuleStatus("contributions", _worst(statuses), figures=figures, notes=tuple(notes))


def safety_valve(
    account: str,
    lowest: Decimal | None,  # None: the account has no balance yet
    below: Decimal,
    reduced: Mapping[str, Decimal],
    fired_last_month: bool,
) -> RuleStatus:
    """Below the floor this month: next month's transfer is reduced (warning). In the reduced
    month itself the card says so; the month after, back to normal."""
    if lowest is None:
        return unknown("safety_valve", "noBalanceYet", account)
    fired = lowest < below
    figures: dict[str, Decimal | None] = {"lowest": quantize(lowest), "below": quantize(below)}
    notes: tuple[str, ...] = ()
    if fired or fired_last_month:
        figures |= {f"reduced:{b}": quantize(v) for b, v in reduced.items()}
        notes = ("valveNextMonth",) if fired else ("valveThisMonth",)
    return RuleStatus("safety_valve", "warning" if fired else "ok", figures=figures,
                      subject=account, notes=notes)  # fmt: skip


QUARTER_ENDS = (3, 6, 9, 12)


def quarter_end(day: date) -> date:
    """The last day of the quarter `day` is in."""
    month = next(m for m in QUARTER_ENDS if m >= day.month)
    return (date(day.year + 1, 1, 1) if month == 12 else date(day.year, month + 1, 1)) - timedelta(
        days=1
    )


def surplus(
    today: date,
    balance: Decimal,  # on the last quarter end, or today while the quarter is open
    end: date,  # that quarter end, or the next one
    above: Decimal,
    keep: Decimal,
    destination: str | None,
) -> RuleStatus:
    """In the month after a quarter end, a balance above `above` that day leaves
    `balance − keep` to move to the destination (warning). Otherwise what it would be today."""
    over = quantize(balance - keep) if balance > above else Decimal("0.00")
    figures: dict[str, Decimal | None] = {
        "balance": quantize(balance), "above": quantize(above), "keep": quantize(keep),
        "surplus": over,
    }  # fmt: skip
    closed = end < today
    status: Status = "warning" if closed and over else "ok"
    note = "quarterOpen" if not closed else "surplusToMove" if over else "noSurplus"
    return RuleStatus("surplus", status, figures=figures, subject=destination,
                      period=f"{end:%Y-%m}", notes=(note,))  # fmt: skip
