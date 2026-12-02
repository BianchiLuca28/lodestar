"""Each bucket's value against its target (issue #101)."""

from datetime import date
from decimal import Decimal

import pytest

from lodestar.domain.buckets import (
    Goal,
    MonthsOfSpending,
    Point,
    Range,
    TrajectoryLine,
    assess,
    average_monthly_spending,
    cash_by_bucket,
    parse_target,
    projection,
    shares,
)
from lodestar.domain.ledger import LineInput

D = Decimal
TODAY = date(2026, 11, 29)


def expense(day: date, amount: str, category: str = "Spesa", excluded: bool = False) -> LineInput:
    return LineInput(day, D(amount), "Banca Aurora", None, category, None, None, None, excluded)


def income(day: date, amount: str) -> LineInput:
    return LineInput(day, D(amount), None, "Banca Aurora", "Stipendio", None, None, None, False)


@pytest.mark.parametrize(
    ("raw", "target"),
    [
        (None, None),
        (22000, Goal(D(22000))),
        ({"min": 1200, "max": 2800}, Range(D(1200), D(2800))),
        ({"months_of_spending": 6}, MonthsOfSpending(6)),
    ],
)
def test_the_three_kinds_of_target(raw: object, target: object) -> None:
    assert parse_target(raw) == target


def test_an_unknown_target_is_refused() -> None:
    with pytest.raises(ValueError, match="unknown"):
        parse_target({"percent": 10})


def test_cash_adds_up_by_the_accounts_bucket() -> None:
    balances = {"Banca Aurora": D("1500.00"), "Contanti": D("50.00"), "Broker Orsa": D("10.00")}
    buckets = {"Banca Aurora": "P1", "Contanti": "P1", "Broker Orsa": "P3"}
    assert cash_by_bucket(balances, buckets) == {"P1": D("1550.00"), "P3": D("10.00")}


@pytest.mark.parametrize(
    ("cash", "status"), [("1199.99", "below"), ("1200", "ok"), ("2800", "ok"), ("2800.01", "above")]
)
def test_a_range_is_below_inside_or_above(cash: str, status: str) -> None:
    check = assess("P1", D(cash), D(0), Range(D(1200), D(2800)), TODAY)
    assert check.status == status


def test_value_is_cash_plus_investments() -> None:
    check = assess("P2", D("100.00"), D("7936.40"), None, TODAY)
    assert (check.cash, check.investments, check.value) == (D("100.00"), D("7936.40"), D("8036.40"))
    assert check.status is None  # no target: value only (P4)


def test_months_of_spending_ok_and_below() -> None:
    target = MonthsOfSpending(6)
    ok = assess("P2", D(0), D("9000"), target, TODAY, monthly_spending=D("1500.00"))
    assert (ok.status, ok.months_covered, ok.needed) == ("ok", D("6.0"), D("9000.00"))
    below = assess("P2", D(0), D("8000"), target, TODAY, monthly_spending=D("1500.00"))
    assert (below.status, below.months_covered) == ("below", D("5.3"))


def test_months_of_spending_without_spending_has_no_status() -> None:
    assert assess("P2", D(0), D("8000"), MonthsOfSpending(6), TODAY).status is None


def test_average_spending_over_the_complete_months_before_this_one() -> None:
    lines = [
        expense(date(2025, 10, 31), "999"),  # before Nov 2025: outside the window
        expense(date(2025, 12, 5), "1200"),
        expense(date(2026, 10, 31), "1200"),
        expense(date(2026, 11, 2), "5000"),  # this month: not complete
        expense(date(2026, 6, 1), "500", excluded=True),
        expense(date(2026, 6, 1), "700", category="Investimenti"),  # stats: false
        income(date(2026, 6, 1), "1800"),
    ]
    assert average_monthly_spending(lines, TODAY, 12, {"Investimenti"}) == D("200.00")


def test_a_younger_ledger_averages_over_its_months() -> None:
    lines = [expense(date(2026, 9, 10), "1000"), expense(date(2026, 10, 10), "500")]
    assert average_monthly_spending(lines, TODAY, 12) == D("750.00")


def test_no_complete_month_no_average() -> None:
    assert average_monthly_spending([expense(date(2026, 11, 2), "10")], TODAY, 12) is None
    assert average_monthly_spending([], TODAY, 12) is None


POINTS = (Point(date(2026, 6, 30), D(1000)), Point(date(2026, 12, 31), D(2500)))


def test_projection_is_a_straight_line_between_points() -> None:
    assert projection(POINTS, date(2026, 6, 30)) == D(1000)
    assert projection(POINTS, date(2026, 12, 31)) == D(2500)
    # 152 of 184 days from 30/06 to 31/12
    assert projection(POINTS, date(2026, 11, 29)) == D("2239.13")


def test_no_projection_outside_the_points() -> None:
    assert projection(POINTS, date(2026, 6, 29)) is None
    assert projection(POINTS, date(2027, 1, 1)) is None
    assert projection((), TODAY) is None


TRAJECTORY = TrajectoryLine(POINTS, warning_below=D(2000))


def test_a_goal_with_the_trajectory_on_track() -> None:
    check = assess("P3", D(10), D("240"), Goal(D(22000)), TODAY, trajectory=TRAJECTORY)
    assert check.status == "ok"  # 250 is less than 2000 under 2239.13
    assert check.progress == D("0.0114")
    assert check.projected == D("2239.13")
    assert check.next_point == POINTS[1]


def test_a_goal_more_than_the_margin_under_the_trajectory_is_below() -> None:
    check = assess("P3", D(0), D("239.12"), Goal(D(22000)), TODAY, trajectory=TRAJECTORY)
    assert check.status == "below"


def test_before_the_first_point_no_status_but_the_next_point() -> None:
    early = date(2026, 1, 15)
    check = assess("P3", D(0), D("500"), Goal(D(22000)), early, trajectory=TRAJECTORY)
    assert (check.status, check.projected, check.next_point) == (None, None, POINTS[0])


def test_a_goal_without_a_trajectory_shows_progress_only() -> None:
    check = assess("P3", D(0), D("11000"), Goal(D(22000)), TODAY)
    assert (check.status, check.progress) == (None, D("0.5000"))


def test_a_range_may_name_the_level_to_keep() -> None:
    target = parse_target({"min": 1500, "max": 3500, "aim": 2000})
    assert target == Range(D(1500), D(3500), D(2000))
    check = assess("P1", D("2600"), D(0), target, TODAY)
    assert check.status == "ok"  # the aim is shown, the range judges


@pytest.mark.parametrize(
    "raw", [{"min": 3500, "max": 1500}, {"min": 1500, "max": 3500, "aim": 4000}]
)
def test_a_range_out_of_order_is_refused(raw: object) -> None:
    with pytest.raises(ValueError, match="min ≤ aim ≤ max"):
        parse_target(raw)


def test_shares_of_the_total_add_up_to_one() -> None:
    values = {"P1": Decimal("1000.00"), "P2": Decimal("1000.00"), "P3": Decimal("1000.00")}
    result = shares(values)
    # a third each would be 0.3333 three times; the largest remainder gets the last 0.0001
    assert sorted(result.values()) == [Decimal("0.3333"), Decimal("0.3333"), Decimal("0.3334")]
    assert sum(result.values(), Decimal(0)) == Decimal(1)


def test_shares_are_fractions_with_four_decimals() -> None:
    values = {"P1": Decimal("1800.00"), "P3": Decimal("4730.00"), "P4": Decimal("3470.00")}
    assert shares(values) == {
        "P1": Decimal("0.1800"),
        "P3": Decimal("0.4730"),
        "P4": Decimal("0.3470"),
    }


def test_a_pillar_at_zero_or_below_gets_no_share() -> None:
    values = {"P1": Decimal("-50.00"), "P2": Decimal("0.00"), "P3": Decimal("2000.00")}
    assert shares(values) == {"P1": None, "P2": None, "P3": Decimal("1.0000")}


def test_with_nothing_to_split_no_pillar_gets_a_share() -> None:
    assert shares({"P1": Decimal("0.00"), "P2": Decimal("-10.00")}) == {"P1": None, "P2": None}
