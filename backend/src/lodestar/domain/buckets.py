"""Each bucket's value against its target (design §0, §6.2, §8 Portafoglio, issue #101).

A bucket is worth the cash of its accounts (accounts.yaml) plus the market value of the
positions whose instrument belongs to it. Its target in buckets.yaml takes one of three forms:

- a {min, max} range (P1), optionally with the aim inside it: below, ok or above;
- {months_of_spending} (P2): how many months of average spending it covers;
- an amount (P3): progress towards it, with the status coming from the plan's trajectory,
  a straight line between its points, and below when more than `warning_below` under it.

No target (P4): the value alone, no status.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from lodestar.domain.ledger import LineInput
from lodestar.domain.money import quantize
from lodestar.domain.stats import expenses_between, income_between, months_back

Status = Literal["ok", "below", "above"]
ONE_DECIMAL = Decimal("0.1")
RATE = Decimal("0.0001")


@dataclass(frozen=True)
class Range:
    min: Decimal
    max: Decimal
    aim: Decimal | None = None  # the level to keep inside the range; shown, not judged


@dataclass(frozen=True)
class MonthsOfSpending:
    months: int


@dataclass(frozen=True)
class Goal:
    amount: Decimal


Target = Range | MonthsOfSpending | Goal | None


def parse_target(raw: Any) -> Target:
    """buckets.yaml's `target`: a number, {min, max} (with an optional aim), {months_of_spending}
    or nothing. Checked at startup, so a target the app can't read stops it with a message."""
    if raw is None:
        return None
    if isinstance(raw, int | float | str | Decimal):
        return Goal(Decimal(str(raw)))
    if isinstance(raw, dict) and set(raw) in ({"min", "max"}, {"min", "max", "aim"}):
        low, high = Decimal(str(raw["min"])), Decimal(str(raw["max"]))
        aim = Decimal(str(raw["aim"])) if "aim" in raw else None
        if low > high or (aim is not None and not low <= aim <= high):
            raise ValueError(f"min ≤ aim ≤ max expected in {raw!r}")
        return Range(low, high, aim)
    if isinstance(raw, dict) and set(raw) == {"months_of_spending"}:
        return MonthsOfSpending(int(raw["months_of_spending"]))
    raise ValueError(f"unknown bucket target {raw!r}")


@dataclass(frozen=True)
class Point:
    date: date
    value: Decimal


@dataclass(frozen=True)
class TrajectoryLine:
    points: tuple[Point, ...]  # oldest first
    warning_below: Decimal


def projection(points: Sequence[Point], day: date) -> Decimal | None:
    """The projected value on `day`: a straight line between the points around it.
    None before the first point or after the last: there is no line to read."""
    for before, after in zip(points, points[1:], strict=False):
        if before.date <= day <= after.date:
            share = Decimal((day - before.date).days) / Decimal((after.date - before.date).days)
            return quantize(before.value + (after.value - before.value) * share)
    if points and points[-1].date == day:
        return points[-1].value
    return None


def average_monthly_spending(
    lines: Iterable[LineInput], today: date, months: int, uncounted: Iterable[str] = ()
) -> Decimal | None:
    """Expenses per month over the `months` complete months before today's, or over fewer
    when the ledger is younger. None without one complete month."""
    all_lines = list(lines)
    if not all_lines:
        return None
    end = today.replace(day=1)
    first = min(line.date for line in all_lines).replace(day=1)
    start = max(months_back(end, months), first)
    count = (end.year - start.year) * 12 + end.month - start.month
    if count <= 0:
        return None
    return quantize(expenses_between(all_lines, start, end, set(uncounted)) / count)


def average_monthly_income(
    lines: Iterable[LineInput], today: date, months: int, uncounted: Iterable[str] = ()
) -> Decimal | None:
    """Income per month over the same complete months as average_monthly_spending (#196)."""
    all_lines = list(lines)
    if not all_lines:
        return None
    end = today.replace(day=1)
    first = min(line.date for line in all_lines).replace(day=1)
    start = max(months_back(end, months), first)
    count = (end.year - start.year) * 12 + end.month - start.month
    if count <= 0:
        return None
    return quantize(income_between(all_lines, start, end, set(uncounted)) / count)


@dataclass(frozen=True)
class BucketCheck:
    bucket: str
    cash: Decimal
    investments: Decimal
    value: Decimal
    target: Target
    status: Status | None  # None: nothing to compare with
    monthly_spending: Decimal | None = None  # months of spending: the average used
    months_covered: Decimal | None = None  # months of spending: value ÷ average
    needed: Decimal | None = None  # months of spending: the value that meets the target
    progress: Decimal | None = None  # goal: value ÷ goal, a fraction
    projected: Decimal | None = None  # goal: the trajectory's value today
    next_point: Point | None = None  # goal: the trajectory's next point after today


def _range_status(value: Decimal, target: Range) -> Status:
    if value < target.min:
        return "below"
    return "above" if value > target.max else "ok"


def assess(
    bucket: str,
    cash: Decimal,
    investments: Decimal,
    target: Target,
    today: date,
    monthly_spending: Decimal | None = None,
    trajectory: TrajectoryLine | None = None,
) -> BucketCheck:
    """The bucket's value and its status against the target, with the numbers behind it."""
    value = quantize(cash + investments)
    base = BucketCheck(bucket, quantize(cash), quantize(investments), value, target, None)
    if isinstance(target, Range):
        return _with(base, status=_range_status(value, target))
    if isinstance(target, MonthsOfSpending):
        if not monthly_spending:
            return base
        needed = quantize(monthly_spending * target.months)
        return _with(
            base,
            status="ok" if value >= needed else "below",
            monthly_spending=monthly_spending,
            months_covered=(value / monthly_spending).quantize(ONE_DECIMAL),
            needed=needed,
        )
    if isinstance(target, Goal):
        progress = (value / target.amount).quantize(RATE) if target.amount else None
        if trajectory is None:
            return _with(base, progress=progress)
        projected = projection(trajectory.points, today)
        status: Status | None = None
        if projected is not None:
            status = "below" if value < projected - trajectory.warning_below else "ok"
        upcoming = next((p for p in trajectory.points if p.date > today), None)
        return _with(
            base, status=status, progress=progress, projected=projected, next_point=upcoming
        )
    return base


def _with(check: BucketCheck, **fields: Any) -> BucketCheck:
    return replace(check, **fields)


def cash_by_bucket(
    balances: Mapping[str, Decimal], account_buckets: Mapping[str, str]
) -> dict[str, Decimal]:
    """Each bucket's cash: the balances of the accounts mapped to it."""
    result: dict[str, Decimal] = {}
    for account, balance in balances.items():
        bucket = account_buckets[account]
        result[bucket] = result.get(bucket, Decimal(0)) + balance
    return result


def shares(values: Mapping[str, Decimal]) -> dict[str, Decimal | None]:
    """Each bucket's share of the total, as a fraction to 4 places (#120). Only buckets worth
    more than zero take part; the rest get None. Rounded by largest remainder, so the shares
    add up to exactly 1."""
    positive = {bucket: value for bucket, value in values.items() if value > 0}
    result: dict[str, Decimal | None] = {bucket: None for bucket in values}
    total = sum(positive.values(), Decimal(0))
    if not total:
        return result
    units = int(1 / RATE)  # 10,000 steps of 0.0001
    exact = {bucket: value * units / total for bucket, value in positive.items()}
    floors = {bucket: int(share) for bucket, share in exact.items()}
    left = units - sum(floors.values())
    by_remainder = sorted(exact, key=lambda b: (exact[b] - floors[b], b), reverse=True)
    for bucket in by_remainder[:left]:
        floors[bucket] += 1
    for bucket, steps in floors.items():
        result[bucket] = (Decimal(steps) * RATE).quantize(RATE)
    return result
