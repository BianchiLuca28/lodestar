"""Month figures for Panoramica (design §8, F10): code computes, the UI only shows (ADR 0006).

Income and expenses follow the direction of each line (CONTEXT.md → Direction); transfers
, lines excluded from stats and lines in categories left out of stats (`stats: false`,
e.g. investment purchases) never count. In the savings rate every income line is income,
refunds included, as in the user's Sheet (user's decision, 28/11/2026). The discretionary
cap is the only figure netted for refunds (design §6.2).
"""

from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from lodestar.domain.ledger import LineInput
from lodestar.domain.money import quantize

RATE = Decimal("0.0001")
YEAR = 12


@dataclass(frozen=True)
class MonthSummary:
    month: date  # its first day
    income: Decimal
    expenses: Decimal
    saved: Decimal  # income − expenses; negative when the month cost more than it brought
    savings_rate: Decimal | None  # saved ÷ income; None without income
    savings_rate_12m: Decimal | None  # the same over this month and the 11 before it
    discretionary: Decimal  # spending in discretionary categories, net of their refunds
    cap: Decimal | None  # the discretionary cap from rules.yaml, if there is one


def months_back(month: date, count: int) -> date:
    """The first day of the month `count` months before `month`."""
    index = month.year * YEAR + month.month - 1 - count
    return date(index // YEAR, index % YEAR + 1, 1)


def _next_month(month: date) -> date:
    return months_back(month, -1)


def _counted(
    lines: Iterable[LineInput], start: date, end: date, uncounted: Collection[str] = ()
) -> list[LineInput]:
    """Lines in [start, end) that are an income or an expense, not a transfer nor excluded."""
    return [
        line
        for line in lines
        if start <= line.date < end
        and not line.exclude_from_stats
        and line.category not in uncounted
        and (line.from_account is None) != (line.to_account is None)
    ]


def _totals(lines: Iterable[LineInput]) -> tuple[Decimal, Decimal]:
    income = sum((line.amount for line in lines if line.from_account is None), Decimal(0))
    expenses = sum((line.amount for line in lines if line.to_account is None), Decimal(0))
    return quantize(income), quantize(expenses)


def _rate(income: Decimal, expenses: Decimal) -> Decimal | None:
    return ((income - expenses) / income).quantize(RATE) if income else None


def month_summary(
    lines: Iterable[LineInput],
    month: date,
    discretionary_categories: Collection[str],
    cap: Decimal | None,
    uncounted_categories: Collection[str] = (),
) -> MonthSummary:
    all_lines = list(lines)
    start = month.replace(day=1)
    end = _next_month(start)
    in_month = _counted(all_lines, start, end, uncounted_categories)
    income, expenses = _totals(in_month)
    since = months_back(start, YEAR - 1)
    year_income, year_expenses = _totals(_counted(all_lines, since, end, uncounted_categories))

    discretionary = Decimal(0)
    for line in in_month:
        if line.category in discretionary_categories:
            discretionary += line.amount if line.to_account is None else -line.amount
    return MonthSummary(
        month=start,
        income=income,
        expenses=expenses,
        saved=quantize(income - expenses),
        savings_rate=_rate(income, expenses),
        savings_rate_12m=_rate(year_income, year_expenses),
        discretionary=quantize(max(discretionary, Decimal(0))),
        cap=cap,
    )
