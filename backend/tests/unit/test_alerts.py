"""Event alerts computed in code (#173): which events today, each with a once-only key."""

from datetime import date
from decimal import Decimal as D

from lodestar.domain.alerts import KINDS, CouponReceived, MaturitySoon, PlannedSoon, alerts
from lodestar.domain.digest import OrderDue
from lodestar.domain.rules import RuleStatus

TODAY = date(2027, 1, 20)


def _keys(found: list) -> list[str]:
    return [a.key for a in found]


def test_only_the_eight_kinds_exist() -> None:
    assert KINDS == ("safety_valve", "contributions", "p3_order", "coupon", "maturity",
                     "p4_review", "planned_expense", "rule_breach")  # fmt: skip


def test_rule_based_events_and_their_keys() -> None:
    rules = [
        RuleStatus("safety_valve", "warning", subject="Banca Aurora", notes=("valveNextMonth",)),
        RuleStatus("contributions", "breach", notes=("transferMissing", "planMissing")),
        RuleStatus("quarterly_order", "warning", notes=("orderDue",),
                   dates={"due": date(2027, 1, 31)}),
        RuleStatus("p4_review_threshold", "warning", subject="P4",
                   figures={"above": D("10000.00")}),
        RuleStatus("emergency_fund", "breach", subject="P2"),
        RuleStatus("discretionary_cap", "ok"),
    ]  # fmt: skip
    order = OrderDue(date(2027, 1, 31), "BTP-15NV32", "IT0005012346", D("2000"), D("1965.40"))

    found = alerts(TODAY, rules, order, [], [], [])

    assert _keys(found) == [
        "safety_valve:2027-01",
        "transfer_missing:2027-01",
        "plan_missing:2027-01",
        "p3_order:2027-01-31",
        "p4_review:10000.00",
        "breach:emergency_fund:P2:2027-01",
    ]
    assert found[3].order == order and found[0].rule is rules[0]


def test_a_contributions_breach_is_not_alerted_twice() -> None:
    rules = [RuleStatus("contributions", "breach", notes=("transferMissing",))]
    assert _keys(alerts(TODAY, rules, None, [], [], [])) == ["transfer_missing:2027-01"]


def test_still_due_is_not_missing_and_an_order_needs_its_month() -> None:
    rules = [
        RuleStatus("contributions", "warning", notes=("transferDue", "planDue")),
        RuleStatus("quarterly_order", "ok", notes=("orderNext",), dates={"due": date(2027, 4, 30)}),
    ]
    assert alerts(TODAY, rules, None, [], [], []) == []


def test_a_breach_lasting_into_next_month_alerts_again_once() -> None:
    rules = [RuleStatus("emergency_fund", "breach", subject="P2")]
    assert _keys(alerts(date(2027, 2, 1), rules, None, [], [], [])) == [
        "breach:emergency_fund:P2:2027-02"
    ]


def test_calendar_events_within_their_windows() -> None:
    coupons = [
        CouponReceived(41, date(2027, 1, 15), D("26.25"), "Cedola BTP"),
        CouponReceived(12, date(2026, 11, 15), D("26.25"), None),  # too old: not announced
    ]
    maturities = [
        MaturitySoon(3, "BTP-15FB27", date(2027, 2, 15)),  # 26 days
        MaturitySoon(4, "Bund-15FB28", date(2028, 2, 15)),
    ]
    planned = [
        PlannedSoon(7, "Assicurazione", D("640.00"), date(2027, 3, 1)),  # 40 days
        PlannedSoon(8, "Vacanza", D("900.00"), date(2027, 7, 1)),
        PlannedSoon(9, "Bollo", D("120.00"), date(2027, 1, 10)),  # overdue, still planned
    ]

    found = alerts(TODAY, [], None, coupons, maturities, planned)

    assert _keys(found) == [
        "coupon:41",
        "maturity:3:2027-02-15",
        "planned:7:2027-03-01",
        "planned:9:2027-01-10",
    ]


def test_a_kind_switched_off_is_never_returned() -> None:
    rules = [RuleStatus("emergency_fund", "breach", subject="P2")]
    coupons = [CouponReceived(41, date(2027, 1, 15), D("26.25"), None)]
    found = alerts(TODAY, rules, None, coupons, [], [], enabled={"rule_breach": False})
    assert _keys(found) == ["coupon:41"]
