"""The numbers a plan proposal derives (issue #195, ADR 0032): code computes them, never a model.

Starting values the user previews before applying: the P1 range is one month of spending up to
one more month of net income, the surplus keeps the middle of it; the safety valve halves each
bucket's contribution; the P3 trajectory adds the contribution every month, with no returns
assumed; its warning is six months of contributions; the emergency fund is months × average
spending. Round figures are to the nearest €100, halves up.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from lodestar.domain.money import quantize

HUNDRED = Decimal(100)
WARNING_MONTHS = 6


def round_100(amount: Decimal) -> Decimal:
    return (amount / HUNDRED).quantize(Decimal(1), rounding=ROUND_HALF_UP) * HUNDRED


@dataclass(frozen=True)
class P1Range:
    min: Decimal
    max: Decimal
    keep: Decimal  # what the quarterly surplus cuts the account back to


def p1_range(spending: Decimal, income: Decimal) -> P1Range:
    low = round_100(spending)
    high = low + round_100(income)
    return P1Range(low, high, round_100((low + high) / 2))


def reduced_transfer(contributions: Mapping[str, Decimal]) -> dict[str, Decimal]:
    """Next month's transfer after the safety valve: each bucket's contribution halved."""
    return {bucket: quantize(amount / 2) for bucket, amount in contributions.items() if amount > 0}


def emergency_amount(months: int, spending: Decimal) -> Decimal:
    return quantize(spending * months)


def _months_between(start: date, end: date) -> int:
    return (end.year - start.year) * 12 + end.month - start.month


def trajectory(
    today: date, current: Decimal, monthly: Decimal, house_date: date
) -> list[tuple[date, Decimal]]:
    """P3's projected value at every 31 December from this year's to the house date's, and at the
    house date: today's value plus one contribution for each month that starts after today."""
    ends = [date(year, 12, 31) for year in range(today.year, house_date.year + 1)]
    dates = [d for d in ends if today <= d < house_date] + [house_date]
    return [(d, quantize(current + monthly * max(_months_between(today, d), 0))) for d in dates]


def trajectory_warning(monthly: Decimal) -> Decimal:
    return round_100(monthly * WARNING_MONTHS)


def surplus_until(house_date: date) -> date:
    """The surplus goes to P3 until the last 31 December at least a year before the house."""
    year_before = date(house_date.year - 1, house_date.month, min(house_date.day, 28))
    on_year_end = (house_date.month, house_date.day) == (12, 31)
    return date(year_before.year if on_year_end else year_before.year - 1, 12, 31)
