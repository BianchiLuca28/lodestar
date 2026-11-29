"""Account balances and the adjustment that closes a balance-check gap (CONTEXT.md)."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from lodestar.domain.ledger import LineInput
from lodestar.domain.money import quantize
from lodestar.domain.stats import months_back

ADJUSTMENT_NOTE = "Riallineamento saldo"


@dataclass(frozen=True)
class AccountTotals:
    """Money that entered and left one account up to a date, excluded lines included."""

    money_in: Decimal
    money_out: Decimal


def balance_of(totals: AccountTotals) -> Decimal:
    return quantize(totals.money_in - totals.money_out)


def gap_between(real: Decimal, computed: Decimal) -> Decimal:
    """Positive when the account holds more than the ledger says."""
    return quantize(real - computed)


def adjustment_for(account: str, on: date, gap: Decimal, category: str) -> LineInput | None:
    """The line that makes the ledger match the real balance; None when they already match."""
    if gap == 0:
        return None
    return LineInput(
        date=on,
        amount=abs(gap),
        from_account=account if gap < 0 else None,
        to_account=account if gap > 0 else None,
        category=category,
        subcategory=None,
        note=ADJUSTMENT_NOTE,
        tag=None,
        exclude_from_stats=True,
    )


@dataclass(frozen=True)
class NetWorthPoint:
    month: date  # its first day; the value is at the month's end
    value: Decimal


def _change(line: LineInput) -> Decimal:
    """How a line moves the sum of all balances: transfers leave it unchanged."""
    gained = line.amount if line.to_account is not None else Decimal(0)
    lost = line.amount if line.from_account is not None else Decimal(0)
    return gained - lost


def net_worth_by_month(lines: Iterable[LineInput], last_month: date) -> list[NetWorthPoint]:
    """Cash net worth (CONTEXT.md) at the end of each month, from the first ledger month to
    `last_month`. Like balances, it counts every line, excluded ones and adjustments included."""
    end = months_back(last_month.replace(day=1), -1)
    by_month: dict[date, Decimal] = {}
    for line in lines:
        if line.date < end:
            month = line.date.replace(day=1)
            by_month[month] = by_month.get(month, Decimal(0)) + _change(line)
    if not by_month:
        return []
    points: list[NetWorthPoint] = []
    month, value = min(by_month), Decimal(0)
    while month < end:
        value += by_month.get(month, Decimal(0))
        points.append(NetWorthPoint(month, quantize(value)))
        month = months_back(month, -1)
    return points
