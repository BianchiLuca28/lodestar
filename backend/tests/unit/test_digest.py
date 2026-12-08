"""The monthly digest's content, computed in code from rule statuses and the calendar (#172)."""

from datetime import date
from decimal import Decimal as D

from lodestar.domain.digest import (
    CouponDue,
    MaturityDue,
    OrderDue,
    PlannedDue,
    build_digest,
    due_this_month,
)
from lodestar.domain.rules import RuleStatus

TODAY = date(2027, 2, 1)


def _closed(transfer: str = "transferOnTime", plan: str | None = "planOnTime") -> list[RuleStatus]:
    notes = (transfer,) + ((plan,) if plan else ())
    return [
        RuleStatus(
            "discretionary_cap", "warning", figures={"spent": D("520.00"), "limit": D("550.00")}
        ),
        RuleStatus("contributions", "ok", notes=notes),
    ]


def _now() -> list[RuleStatus]:
    return [
        RuleStatus("discretionary_cap", "ok", figures={"spent": D("0.00"), "limit": D("550.00")}),
        RuleStatus("p1_range", "ok", subject="Banca Aurora",
                   figures={"balance": D("1800.00"), "min": D("1200.00"), "max": D("2800.00")}),
        RuleStatus("contributions", "warning", notes=("transferDue", "planDue")),
        RuleStatus("trajectory", "warning", subject="P3",
                   figures={"value": D("2100.00"), "projected": D("2700.00"), "gap": D("-600.00")}),
        RuleStatus("p3_horizon", "not_evaluated", reason="noHouseDate"),
    ]  # fmt: skip


def test_the_five_numbers_come_from_the_closed_month_and_today() -> None:
    digest = build_digest(TODAY, _closed(), _now(), D("15234.50"), [])

    assert digest.closed == date(2027, 1, 1)
    assert digest.liquidity is not None and digest.liquidity.figures["balance"] == D("1800.00")
    assert digest.transfer_done is True and digest.plan_done is True
    assert digest.net_worth == D("15234.50")
    assert digest.trajectory is not None and digest.trajectory.figures["gap"] == D("-600.00")
    # last month's spending, not this month's (about zero on the 1st)
    assert digest.discretionary is not None and digest.discretionary.figures["spent"] == D("520.00")


def test_a_late_transfer_counts_as_done_a_missing_one_does_not() -> None:
    late = build_digest(TODAY, _closed("transferLate", "planMissing"), _now(), D(0), [])
    assert late.transfer_done is True and late.plan_done is False
    no_plan = build_digest(TODAY, _closed("transferMissing", None), _now(), D(0), [])
    assert no_plan.transfer_done is False and no_plan.plan_done is None


def test_every_rule_not_ok_today_is_listed_in_order() -> None:
    digest = build_digest(TODAY, _closed(), _now(), D(0), [])
    assert [r.kind for r in digest.attention] == ["contributions", "trajectory", "p3_horizon"]


def test_without_rules_the_numbers_are_missing_not_invented() -> None:
    digest = build_digest(TODAY, [], [], D(0), [])
    assert digest.liquidity is None and digest.trajectory is None and digest.discretionary is None
    assert digest.transfer_done is None and digest.plan_done is None


def test_due_this_month_keeps_only_this_months_items_by_date() -> None:
    today = date(2027, 1, 1)
    due = due_this_month(
        today,
        order=OrderDue(date(2027, 1, 31), "BTP-15NV32", "IT0005012346", D("2000"), D("1965.40")),
        coupons=[CouponDue(date(2027, 1, 15), "Bund-15FB28", D("43.75")),
                 CouponDue(date(2027, 2, 15), "BTP-15NV32", D("30.10"))],
        maturities=[MaturityDue(date(2027, 1, 20), "BTP-15NV26"),
                    MaturityDue(date(2027, 3, 1), "Bund-15FB28")],
        planned=[PlannedDue("Dentista", D("400.00"), date(2027, 1, 25)),
                 PlannedDue("Assicurazione", D("300.00"), date(2026, 12, 10)),  # overdue
                 PlannedDue("Vacanza", D("900.00"), date(2027, 7, 1)),
                 PlannedDue("Senza data", D("50.00"), None)],
    )  # fmt: skip

    assert [(d.kind, d.date) for d in due] == [
        ("january_review", None),
        ("planned", date(2026, 12, 10)),
        ("coupon", date(2027, 1, 15)),
        ("maturity", date(2027, 1, 20)),
        ("planned", date(2027, 1, 25)),
        ("p3_order", date(2027, 1, 31)),
    ]
    order = due[-1]
    assert order.name == "BTP-15NV32" and order.isin == "IT0005012346"
    assert order.nominal == D("2000") and order.amount == D("1965.40")


def test_no_order_outside_its_month_and_no_review_outside_january() -> None:
    due = due_this_month(
        TODAY,
        order=OrderDue(date(2027, 4, 30), "BTP-15NV32", "IT0005012346", D("1000"), D("980")),
        coupons=[], maturities=[], planned=[],
    )  # fmt: skip
    assert due == []


def test_this_months_transfer_and_plan_not_done_yet_are_due() -> None:
    today = date(2026, 12, 8)
    contributions = RuleStatus(
        "contributions", "breach",
        figures={"expected": D("650.00"), "paid": None, "by_day": D(2),
                 "plan_amount": D("300.00"), "plan_by_day": D(10)},
        notes=("transferMissing", "planDue"),
    )  # fmt: skip
    due = due_this_month(today, None, [], [], [], contributions=contributions)
    assert [(d.kind, d.date, d.amount) for d in due] == [
        ("transfer", date(2026, 12, 2), D("650.00")),
        ("savings_plan", date(2026, 12, 10), D("300.00")),
    ]
    done = RuleStatus("contributions", "ok", figures={"by_day": D(2)}, notes=("transferOnTime",))
    assert due_this_month(today, None, [], [], [], contributions=done) == []
