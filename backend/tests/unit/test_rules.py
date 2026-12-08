"""The plan's rules checked by code (issue #164, design §6.2, ADR 0006): each rule gives ok,
warning or breach with the numbers behind it; a rule without data says why."""

from datetime import date
from decimal import Decimal

import pytest

from lodestar.api.rules import Facts, evaluate
from lodestar.config.models import (
    DiscretionaryCap,
    EmergencyFund,
    NeverTouch,
    P1Range,
    P4ReviewThreshold,
    QuarterlyOrder,
    SavingsRate,
    Trajectory,
    TrajectoryPoint,
)
from lodestar.domain.ledger import LineInput
from lodestar.domain.rules import Sale, bucket_outflows

TODAY = date(2026, 11, 20)
D = Decimal


def facts(**change: object) -> Facts:
    base: dict[str, object] = {
        "today": TODAY,
        "discretionary": D("300.00"),
        "balances": {"Banca Aurora": D("2000.00")},
        "last_month": date(2026, 10, 1),
        "last_month_savings_rate": D("0.4000"),
        "bucket_values": {"P2": D("7000.00"), "P3": D("2400.00"), "P4": D("5000.00")},
        "monthly_spending": D("1000.00"),
        "outflows": {},
        "balance_on": lambda _account, _day: D(0),
    }
    return Facts(**(base | change))  # type: ignore[arg-type]


def one(rule: object, **change: object):  # type: ignore[no-untyped-def]
    [status] = evaluate([rule], facts(**change))  # type: ignore[list-item]
    return status


CAP = DiscretionaryCap(kind="discretionary_cap", limit=D("550"), plan_section=["5.6"])


@pytest.mark.parametrize(
    ("spent", "status"),
    [("300.00", "ok"), ("495.00", "ok"), ("495.01", "warning"), ("550.00", "warning"),
     ("550.01", "breach")],
)  # fmt: skip
def test_the_discretionary_cap_warns_past_90_percent_and_breaches_past_the_cap(
    spent: str, status: str
) -> None:
    result = one(CAP, discretionary=D(spent))
    assert result.status == status
    assert result.figures == {"spent": D(spent), "limit": D("550.00")}
    assert (result.kind, result.plan_section) == ("discretionary_cap", ("5.6",))


RANGE = P1Range(kind="p1_range", account="Banca Aurora", min=D("1200"), max=D("2800"),
                plan_section=["5.2"])  # fmt: skip


@pytest.mark.parametrize(
    ("balance", "status"),
    [("1199.99", "breach"), ("1200.00", "ok"), ("2800.00", "ok"), ("2800.01", "warning")],
)
def test_the_liquidity_account_below_its_range_is_a_breach_above_it_a_warning(
    balance: str, status: str
) -> None:
    result = one(RANGE, balances={"Banca Aurora": D(balance)})
    assert result.status == status
    assert result.subject == "Banca Aurora"
    assert result.figures == {"balance": D(balance), "min": D("1200.00"), "max": D("2800.00")}


RATE = SavingsRate(kind="savings_rate", min=D("0.30"), plan_section=["3"])


def test_a_month_saving_less_than_the_target_is_only_a_warning() -> None:
    assert one(RATE).status == "ok"
    low = one(RATE, last_month_savings_rate=D("0.2000"))
    assert (low.status, low.figures) == ("warning", {"rate": D("0.2000"), "min": D("0.30")})
    assert low.period == "2026-10"
    none = one(RATE, last_month_savings_rate=None)
    assert (none.status, none.reason) == ("not_evaluated", "noIncomeLastMonth")


FUND = EmergencyFund(kind="emergency_fund", bucket="P2", months_of_spending=6,
                     average_over_months=12, plan_section=["5.3"])  # fmt: skip


def test_an_emergency_fund_short_of_its_months_is_a_breach() -> None:
    ok = one(FUND)  # 7.000 covers 7 months of 1.000
    assert ok.status == "ok"
    assert ok.figures == {"value": D("7000.00"), "needed": D("6000.00"),
                          "monthly_spending": D("1000.00"), "months": D("6")}  # fmt: skip
    short = one(FUND, bucket_values={"P2": D("5999.99")})
    assert short.status == "breach"
    empty = one(FUND, monthly_spending=None)
    assert (empty.status, empty.reason) == ("not_evaluated", "noSpendingYet")


NEVER = NeverTouch(kind="never_touch", buckets=["P2", "P4"], plan_section=["5.1"])


def test_any_money_out_of_an_untouchable_bucket_is_a_warning() -> None:
    assert one(NEVER).status == "ok"
    touched = one(NEVER, outflows={"P4": D("170.00")})
    assert touched.status == "warning"
    assert touched.figures == {"P2": D("0.00"), "P4": D("170.00")}


P4 = P4ReviewThreshold(kind="p4_review_threshold", bucket="P4", above=D("8000"),
                       plan_section=["5.5"])  # fmt: skip


def test_p4_crossing_its_threshold_asks_for_a_decision_without_showing_its_value() -> None:
    below = one(P4)
    assert below.status == "ok"
    assert below.figures == {"above": D("8000.00")}  # never P4's value (the plan: don't look)
    assert one(P4, bucket_values={"P4": D("8000.01")}).status == "warning"


LINE = Trajectory(kind="trajectory", bucket="P3", warning_below=D("2000"), plan_section=["7"],
                  points=[TrajectoryPoint(date=date(2026, 6, 30), value=D("1000")),
                          TrajectoryPoint(date=date(2026, 12, 31), value=D("2500"))])  # fmt: skip


def test_p3_more_than_the_margin_under_its_trajectory_is_a_warning() -> None:
    ok = one(LINE)
    assert ok.status == "ok"
    projected = ok.figures["projected"]
    assert projected is not None and D("2000") < projected < D("2500")
    assert ok.figures["warning_below"] == D("2000.00")
    far = one(LINE, bucket_values={"P3": projected - D("2000.01")})
    assert far.status == "warning"
    early = one(LINE, today=date(2026, 1, 1))
    assert (early.status, early.reason) == ("not_evaluated", "noTrajectoryPoint")


def test_a_kind_evaluated_in_a_later_slice_is_listed_not_hidden() -> None:
    order = QuarterlyOrder(kind="quarterly_order", bucket="P3", months=[1, 4, 7, 10],
                           plan_section=["5.4"])  # fmt: skip
    [cap, later] = evaluate([CAP, order], facts())
    assert cap.kind == "discretionary_cap"
    assert (later.kind, later.status, later.reason) == (
        "quarterly_order", "not_evaluated", "notCheckedYet"
    )  # fmt: skip


def test_money_out_of_a_bucket_counts_its_accounts_and_the_sales_of_its_instruments() -> None:
    def line(day: date, **kw: object) -> LineInput:
        fields: dict[str, object] = {
            "date": day, "amount": D("50.00"), "from_account": None, "to_account": None,
            "category": "x", "subcategory": None, "note": None, "tag": None,
            "exclude_from_stats": False,
        }  # fmt: skip
        return LineInput(**(fields | kw))  # type: ignore[arg-type]

    lines = [
        line(date(2026, 11, 3), from_account="Libretto Postale"),  # out of P2's account
        line(date(2026, 10, 30), from_account="Libretto Postale"),  # last month
        line(date(2026, 11, 4), to_account="Libretto Postale"),  # money in
        line(date(2026, 11, 5), from_account="Banca Aurora"),  # out of P1: counted for P1
    ]
    sales = [Sale(date(2026, 11, 10), "P4", D("340.00")), Sale(date(2026, 9, 1), "P4", D("1"))]
    accounts = {"Libretto Postale": "P2", "Banca Aurora": "P1"}
    assert bucket_outflows(lines, sales, accounts, TODAY) == {
        "P1": D("50.00"), "P2": D("50.00"), "P4": D("340.00")
    }  # fmt: skip
