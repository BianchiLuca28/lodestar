"""The plan's monthly calendar checked by code (issue #165, design §6.2): this month's transfer
and savings plan, the safety valve and the quarter-end surplus."""

from collections.abc import Callable
from datetime import date
from decimal import Decimal

from lodestar.api.rules import Facts, evaluate
from lodestar.config.models import (
    Contributions,
    SafetyValve,
    SavingsPlan,
    Surplus,
    SurplusDestination,
    Transfer,
)
from lodestar.domain.ledger import LineInput
from lodestar.domain.rules import RuleStatus

D = Decimal
BANK, BROKER = "Banca Aurora", "Broker Orsa"

VALVE = SafetyValve(kind="safety_valve", account=BANK, below=D("1200"),
                    reduced_transfer={"P3": D("175"), "P4": D("150")},
                    plan_section=["5.2"])  # fmt: skip
PAY = Contributions(
    kind="contributions",
    transfer=Transfer.model_validate({"from": BANK, "to": BROKER, "amount": 650, "by_day": 3}),
    savings_plan=SavingsPlan(instrument="VWCE", amount=D("300"), by_day=6),
    plan_section=["3"],
)
SURPLUS = Surplus(
    kind="surplus", account=BANK, above=D("2800"), keep=D("2400"),
    destination=[SurplusDestination(bucket="P3", until=date(2029, 12, 31)),
                 SurplusDestination.model_validate({"bucket": "P4", "from": "2030-01-01"})],
    plan_section=["5.2"],
)  # fmt: skip


def line(day: date, amount: str, source: str | None = BANK, to: str | None = BROKER) -> LineInput:
    return LineInput(day, D(amount), source, to, "x", None, None, None, False)


def flat(value: str) -> Callable[[str, date], Decimal]:
    return lambda _account, _day: D(value)


def check(rule: object, today: date, **change: object) -> RuleStatus:
    base: dict[str, object] = {
        "today": today,
        "discretionary": D(0),
        "balances": {},
        "last_month": date(today.year, today.month, 1),
        "last_month_savings_rate": None,
        "bucket_values": {},
        "monthly_spending": None,
        "outflows": {},
        "balance_on": flat("2000"),
    }
    [status] = evaluate([rule, VALVE], Facts(**(base | change)))[:1]  # type: ignore[arg-type,list-item]
    return status


# contributions


def test_a_transfer_and_a_purchase_on_time_are_ok() -> None:
    result = check(PAY, date(2026, 11, 20), lines=[line(date(2026, 11, 2), "650.00")],
                   buys={"VWCE": [date(2026, 11, 5)]})  # fmt: skip
    assert result.status == "ok"
    assert result.notes == ("transferOnTime", "planOnTime")
    assert result.figures["expected"] == D("650.00")
    assert result.figures["paid"] == D("650.00")
    assert result.figures["by_day"] == D(3)


def test_a_transfer_still_due_is_a_warning_and_missing_after_its_day_a_breach() -> None:
    due = check(PAY, date(2026, 11, 2))
    assert (due.status, due.notes) == ("warning", ("transferDue", "planDue"))
    missing = check(PAY, date(2026, 11, 20), buys={"VWCE": [date(2026, 11, 5)]})
    assert (missing.status, missing.notes) == ("breach", ("transferMissing", "planOnTime"))
    assert missing.figures["paid"] is None


def test_a_late_or_smaller_transfer_and_a_late_purchase_are_warnings() -> None:
    late = check(PAY, date(2026, 11, 20), lines=[line(date(2026, 11, 4), "650.00")],
                 buys={"VWCE": [date(2026, 11, 9)]})  # fmt: skip
    assert (late.status, late.notes) == ("warning", ("transferLate", "planLate"))
    short = check(PAY, date(2026, 11, 20), lines=[line(date(2026, 11, 2), "600.00")],
                  buys={"VWCE": [date(2026, 11, 5)]})  # fmt: skip
    assert (short.status, short.notes) == ("warning", ("transferShort", "planOnTime"))


def test_last_month_lines_and_other_accounts_do_not_count() -> None:
    lines = [line(date(2026, 10, 2), "650.00"), line(date(2026, 11, 2), "650.00", to="Altro")]
    assert check(PAY, date(2026, 11, 20), lines=lines).notes[0] == "transferMissing"


def test_the_savings_plan_is_not_checked_before_it_starts() -> None:
    later = PAY.model_copy(update={"savings_plan": SavingsPlan(
        instrument="VWCE", amount=D("300"), by_day=6, start=date(2026, 12, 1))})  # fmt: skip
    result = check(later, date(2026, 11, 20), lines=[line(date(2026, 11, 2), "650.00")])
    assert (result.status, result.notes) == ("ok", ("transferOnTime",))


def test_after_the_valve_fired_the_transfer_expected_is_the_reduced_one() -> None:
    dip = [line(date(2026, 10, 10), "400.00", to=None)]  # October: 1500 → 1100
    result = check(PAY, date(2026, 11, 20), balance_on=flat("1500"),
                   lines=[*dip, line(date(2026, 11, 2), "325.00")],
                   buys={"VWCE": [date(2026, 11, 5)]})  # fmt: skip
    assert result.status == "ok"
    assert result.figures["expected"] == D("325.00")
    assert result.notes == ("transferReduced", "transferOnTime", "planOnTime")


# safety valve


def test_the_valve_fires_when_the_account_dipped_below_its_floor_this_month() -> None:
    lines = [
        line(date(2026, 11, 10), "400.00", to=None),  # 1500 → 1100
        line(date(2026, 11, 12), "1000.00", source=None, to=BANK),
    ]  # back to 2100
    fired = check(VALVE, date(2026, 11, 20), balance_on=flat("1500"), lines=lines)
    assert (fired.status, fired.subject, fired.notes) == ("warning", BANK, ("valveNextMonth",))
    assert fired.figures == {"lowest": D("1100.00"), "below": D("1200.00"),
                             "reduced:P3": D("175.00"), "reduced:P4": D("150.00")}  # fmt: skip


def test_the_month_after_the_transfer_is_reduced_then_back_to_normal() -> None:
    lines = [line(date(2026, 11, 10), "400.00", to=None)]
    reduced = check(VALVE, date(2026, 12, 10), balance_on=flat("1500"), lines=lines)
    assert (reduced.status, reduced.notes) == ("ok", ("valveThisMonth",))
    assert reduced.figures["reduced:P3"] == D("175.00")
    normal = check(VALVE, date(2027, 1, 10), balance_on=flat("1500"), lines=lines)
    assert (normal.status, normal.notes) == ("ok", ())
    assert normal.figures == {"lowest": D("1500.00"), "below": D("1200.00")}


# surplus


def by_day(values: dict[date, str], other: str = "2000") -> Callable[[str, date], Decimal]:
    return lambda _account, day: D(values.get(day, other))


def test_the_month_after_a_quarter_end_the_surplus_is_to_move() -> None:
    result = check(SURPLUS, date(2027, 1, 15), balance_on=by_day({date(2026, 12, 31): "3000"}))
    assert (result.status, result.subject, result.period) == ("warning", "P3", "2026-12")
    assert result.notes == ("surplusToMove",)
    assert result.figures == {"balance": D("3000.00"), "above": D("2800.00"),
                              "keep": D("2400.00"), "surplus": D("600.00")}  # fmt: skip


def test_the_destination_is_the_one_valid_on_the_quarter_end() -> None:
    before = check(SURPLUS, date(2030, 1, 15), balance_on=by_day({date(2029, 12, 31): "3000"}))
    assert before.subject == "P3"
    after = check(SURPLUS, date(2030, 4, 15), balance_on=by_day({date(2030, 3, 31): "3000"}))
    assert after.subject == "P4"


def test_a_quarter_end_without_surplus_is_ok() -> None:
    result = check(SURPLUS, date(2027, 1, 15), balance_on=by_day({date(2026, 12, 31): "2800"}))
    assert (result.status, result.notes) == ("ok", ("noSurplus",))
    assert result.figures["surplus"] == D("0.00")


def test_a_quarter_not_over_shows_what_the_surplus_would_be_today() -> None:
    result = check(SURPLUS, date(2026, 12, 31), balance_on=by_day({date(2026, 12, 31): "3100"}))
    assert (result.status, result.notes, result.period) == ("ok", ("quarterOpen",), "2026-12")
    assert result.figures["surplus"] == D("700.00")
    february = check(SURPLUS, date(2027, 2, 10))  # January's warning is over
    assert (february.status, february.notes, february.period) == ("ok", ("quarterOpen",),
                                                                  "2027-03")  # fmt: skip


def test_a_month_before_the_account_appears_in_the_ledger_does_not_fire_the_valve() -> None:
    result = check(VALVE, date(2026, 11, 20), balance_on=flat("0"),
                   lines=[line(date(2026, 11, 1), "2000.00", source=None, to=BANK)])  # fmt: skip
    assert (result.status, result.notes) == ("ok", ())


def test_an_account_not_in_the_ledger_yet_is_not_evaluated() -> None:
    result = check(VALVE, date(2026, 11, 20), balance_on=flat("0"))
    assert (result.status, result.reason) == ("not_evaluated", "noBalanceYet")
