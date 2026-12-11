"""The numbers a plan proposal derives in code (#195): never written by a model."""

from datetime import date
from decimal import Decimal as D

from lodestar.domain.plan_builder import (
    emergency_amount,
    p1_range,
    reduced_transfer,
    round_100,
    surplus_until,
    trajectory,
    trajectory_warning,
)


def test_amounts_round_to_the_nearest_hundred_halves_up() -> None:
    assert [round_100(D(v)) for v in ("1449.99", "1450", "1550", "49")] == [
        D(1400),
        D(1500),
        D(1600),
        D(0),
    ]


def test_p1_range_is_a_month_of_spending_up_to_one_more_month_of_income() -> None:
    p1 = p1_range(spending=D("1480.50"), income=D(2150))
    assert (p1.min, p1.max, p1.keep) == (D(1500), D(3700), D(2600))


def test_the_safety_valve_halves_each_buckets_contribution() -> None:
    assert reduced_transfer({"P3": D(350), "P4": D(300), "P2": D(0)}) == {
        "P3": D(175),
        "P4": D(150),
    }
    assert reduced_transfer({"P3": D("125.25")}) == {"P3": D("62.62")}  # half to even, as all money


def test_the_emergency_fund_is_months_times_average_spending() -> None:
    assert emergency_amount(6, D("1480.50")) == D("8883.00")


def test_the_p3_trajectory_adds_a_contribution_a_month_to_each_year_end_and_the_house() -> None:
    points = trajectory(today=date(2026, 12, 11), current=D(2000), monthly=D(350),
                        house_date=date(2031, 6, 30))  # fmt: skip
    assert points == [
        (date(2026, 12, 31), D(2000)),  # this month's contribution is not in yet
        (date(2027, 12, 31), D(6200)),
        (date(2028, 12, 31), D(10400)),
        (date(2029, 12, 31), D(14600)),
        (date(2030, 12, 31), D(18800)),
        (date(2031, 6, 30), D(20900)),
    ]


def test_a_house_date_on_a_year_end_is_one_point_not_two() -> None:
    points = trajectory(date(2026, 1, 15), D(0), D(100), date(2027, 12, 31))
    assert [p[0] for p in points] == [date(2026, 12, 31), date(2027, 12, 31)]


def test_the_trajectory_warning_is_six_months_of_contributions_rounded() -> None:
    assert trajectory_warning(D(350)) == D(2100)


def test_the_surplus_goes_to_p3_until_the_last_year_end_a_year_before_the_house() -> None:
    assert surplus_until(date(2031, 6, 30)) == date(2029, 12, 31)
    assert surplus_until(date(2031, 12, 31)) == date(2030, 12, 31)


def test_no_model_is_involved_in_building_or_writing_a_plan() -> None:
    """#195: code builds the plan; the interview (#196) only fills the answers."""
    from pathlib import Path

    src = Path(__file__).resolve().parents[2] / "src" / "lodestar"
    for module in ("domain/plan_builder.py", "config/plan_files.py", "config/proposal.py",
                   "adapters/plan_writer.py", "api/plan_proposal.py"):  # fmt: skip
        text = (src / module).read_text(encoding="utf-8")
        assert "lodestar.ai" not in text and "langchain" not in text and "langgraph" not in text
