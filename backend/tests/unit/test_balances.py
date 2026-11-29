from datetime import date
from decimal import Decimal

from lodestar.domain.balances import (
    AccountTotals,
    NetWorthPoint,
    adjustment_for,
    balance_of,
    gap_between,
    net_worth_by_month,
)
from lodestar.domain.direction import Direction, direction_of
from lodestar.domain.ledger import LineInput


def test_balance_is_money_in_minus_money_out() -> None:
    assert balance_of(AccountTotals(Decimal("2150.00"), Decimal("92.50"))) == Decimal("2057.50")


def test_balance_can_be_negative() -> None:
    assert balance_of(AccountTotals(Decimal("0.00"), Decimal("5.00"))) == Decimal("-5.00")


def test_gap_is_real_minus_computed() -> None:
    assert gap_between(real=Decimal("1000.00"), computed=Decimal("980.50")) == Decimal("19.50")
    assert gap_between(real=Decimal("900.00"), computed=Decimal("980.50")) == Decimal("-80.50")


def test_positive_gap_becomes_an_income_into_the_account() -> None:
    line = adjustment_for("Banca Aurora", date(2026, 3, 1), Decimal("19.50"), "❓ Varie")
    assert line is not None
    assert direction_of(line.from_account, line.to_account) is Direction.INCOME
    assert line.to_account == "Banca Aurora"
    assert line.amount == Decimal("19.50")
    assert line.exclude_from_stats is True
    assert line.category == "❓ Varie"
    assert line.date == date(2026, 3, 1)


def test_negative_gap_becomes_an_expense_from_the_account() -> None:
    line = adjustment_for("Contanti", date(2026, 3, 1), Decimal("-80.50"), "❓ Varie")
    assert line is not None
    assert line.from_account == "Contanti" and line.to_account is None
    assert line.amount == Decimal("80.50")


def test_zero_gap_needs_no_adjustment() -> None:
    assert adjustment_for("Contanti", date(2026, 3, 1), Decimal("0.00"), "❓ Varie") is None


# Cash net worth by month (issue #96)


BANK, CASH, BROKER = "Banca Aurora", "Contanti", "Broker Orsa"


def move(
    day: date, amount: str, source: str | None, target: str | None, excluded: bool = False
) -> LineInput:
    return LineInput(
        date=day,
        amount=Decimal(amount),
        from_account=source,
        to_account=target,
        category="❓ Varie",
        subcategory=None,
        note=None,
        tag=None,
        exclude_from_stats=excluded,
    )


def test_net_worth_is_the_sum_of_balances_at_each_month_end() -> None:
    lines = [
        move(date(2026, 1, 27), "2000.00", None, BANK),  # salary
        move(date(2026, 1, 30), "50.00", BANK, None),  # an expense
        move(date(2026, 2, 3), "500.00", BANK, BROKER),  # a transfer: no change
        move(date(2026, 2, 10), "100.00", BANK, CASH),
        move(date(2026, 3, 15), "30.00", CASH, None),
    ]
    assert net_worth_by_month(lines, date(2026, 3, 1)) == [
        NetWorthPoint(date(2026, 1, 1), Decimal("1950.00")),
        NetWorthPoint(date(2026, 2, 1), Decimal("1950.00")),
        NetWorthPoint(date(2026, 3, 1), Decimal("1920.00")),
    ]


def test_adjustments_and_excluded_lines_still_count() -> None:
    lines = [
        move(date(2026, 1, 5), "1000.00", None, BANK),
        move(date(2026, 1, 31), "12.34", None, BANK, excluded=True),  # an adjustment
        move(date(2026, 2, 1), "4000.00", None, BANK, excluded=True),  # an inheritance
    ]
    assert [p.value for p in net_worth_by_month(lines, date(2026, 2, 1))] == [
        Decimal("1012.34"),
        Decimal("5012.34"),
    ]


def test_months_without_lines_carry_the_value_forward() -> None:
    lines = [
        move(date(2025, 11, 5), "100.00", None, BANK),
        move(date(2026, 2, 5), "1.00", BANK, None),
    ]
    points = net_worth_by_month(lines, date(2026, 2, 1))
    assert [(p.month, p.value) for p in points] == [
        (date(2025, 11, 1), Decimal("100.00")),
        (date(2025, 12, 1), Decimal("100.00")),
        (date(2026, 1, 1), Decimal("100.00")),
        (date(2026, 2, 1), Decimal("99.00")),
    ]


def test_lines_after_the_chosen_month_are_left_out() -> None:
    lines = [
        move(date(2026, 1, 5), "100.00", None, BANK),
        move(date(2026, 2, 1), "7.00", None, BANK),
    ]
    assert net_worth_by_month(lines, date(2026, 1, 1)) == [
        NetWorthPoint(date(2026, 1, 1), Decimal("100.00"))
    ]


def test_no_lines_up_to_the_month_means_no_points() -> None:
    assert net_worth_by_month([], date(2026, 1, 1)) == []
    assert net_worth_by_month([move(date(2026, 5, 1), "1.00", None, BANK)], date(2026, 1, 1)) == []
