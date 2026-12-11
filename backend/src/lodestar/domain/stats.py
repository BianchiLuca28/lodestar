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


@dataclass(frozen=True)
class LedgerTotals:
    """Totals of some ledger lines, spending and income counted as Panoramica counts them."""

    expense: Decimal  # counted expenses (refunds not netted), as the month summary
    income: Decimal  # counted incomes, refunds included
    transfer: Decimal  # moves between the user's own accounts
    uncounted_expense: Decimal  # expenses left out of stats: investments, lines excluded
    uncounted_income: Decimal  # incomes left out of stats: e.g. coupons, sales


def ledger_totals(lines: Iterable[LineInput], uncounted: Collection[str] = ()) -> LedgerTotals:
    """What query_ledger reports (#203), so the agents give the same spending as Panoramica."""
    every = list(lines)
    counted = _counted(every, date.min, date.max, uncounted)
    income, expenses = _totals(counted)
    kept = {id(line) for line in counted}
    left_out = [
        line
        for line in every
        if id(line) not in kept and (line.from_account is None) != (line.to_account is None)
    ]
    out_income, out_expenses = _totals(left_out)
    transfer = sum(
        (line.amount for line in every if line.from_account and line.to_account), Decimal(0)
    )
    return LedgerTotals(expenses, income, quantize(transfer), out_expenses, out_income)


def expenses_between(
    lines: Iterable[LineInput], start: date, end: date, uncounted: Collection[str] = ()
) -> Decimal:
    """Counted expenses in [start, end), as the month summary counts them."""
    return _totals(_counted(lines, start, end, uncounted))[1]


def income_between(
    lines: Iterable[LineInput], start: date, end: date, uncounted: Collection[str] = ()
) -> Decimal:
    """Counted income in [start, end), as the month summary counts it."""
    return _totals(_counted(lines, start, end, uncounted))[0]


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


def savings_rate_by_month(
    lines: Iterable[LineInput], last_month: date, uncounted_categories: Collection[str] = ()
) -> list[tuple[date, Decimal | None]]:
    """The savings rate of each month (its first day) from the first ledger month to
    `last_month`, counted as the month summary counts it; None for a month without income
    (issue #116)."""
    end = _next_month(last_month.replace(day=1))
    all_lines = [line for line in lines if line.date < end]
    if not all_lines:
        return []
    month = min(line.date for line in all_lines).replace(day=1)
    rates = []
    while month < end:
        following = _next_month(month)
        income, expenses = _totals(_counted(all_lines, month, following, uncounted_categories))
        rates.append((month, _rate(income, expenses)))
        month = following
    return rates


@dataclass(frozen=True)
class CategorySpending:
    category: str
    spent: Decimal  # expenses minus the refunds in the same category; always > 0


def _net_spending(lines: Iterable[LineInput]) -> Decimal:
    """Expenses minus incomes (refunds) of already counted lines."""
    return sum(
        (line.amount if line.to_account is None else -line.amount for line in lines), Decimal(0)
    )


def _name_key(name: str) -> str:
    """A category's name without its leading emoji, for alphabetical order."""
    return "".join(ch for ch in name if ch.isalnum() or ch.isspace()).strip().casefold()


def spending_by_category(
    lines: Iterable[LineInput],
    start: date,
    end: date,
    uncounted_categories: Collection[str] = (),
) -> list[CategorySpending]:
    """Where the money went in [start, end): categories with net spending, largest first."""
    by_category: dict[str, list[LineInput]] = {}
    for line in _counted(lines, start, end, uncounted_categories):
        by_category.setdefault(line.category, []).append(line)
    spent = [
        CategorySpending(category, quantize(_net_spending(group)))
        for category, group in by_category.items()
    ]
    return sorted(
        (c for c in spent if c.spent > 0), key=lambda c: (-c.spent, _name_key(c.category))
    )


TRIP_PREFIX = "vacanza"  # trip tags read "Vacanza <name> - <year>" (CONTEXT.md → Trip)


@dataclass(frozen=True)
class TripTotal:
    tag: str
    spent: Decimal  # expenses minus refunds with the trip's tag; never below zero
    first_day: date
    last_day: date


def trip_totals(
    lines: Iterable[LineInput], uncounted_categories: Collection[str] = ()
) -> list[TripTotal]:
    """One row per tag starting with "Vacanza" (any case), newest trip first."""
    by_tag: dict[str, list[LineInput]] = {}
    for line in _counted(lines, date.min, date.max, uncounted_categories):
        if line.tag and line.tag.strip().casefold().startswith(TRIP_PREFIX):
            by_tag.setdefault(line.tag, []).append(line)
    trips = [
        TripTotal(
            tag=tag,
            spent=quantize(max(_net_spending(group), Decimal(0))),
            first_day=min(line.date for line in group),
            last_day=max(line.date for line in group),
        )
        for tag, group in by_tag.items()
    ]
    trips.sort(key=lambda t: t.tag)
    return sorted(trips, key=lambda t: t.first_day, reverse=True)
