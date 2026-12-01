"""The bond calendar: maturities and the next 12 months of coupons, gross and net (issue #103)."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

from lodestar.domain.coupons import Bond, Holding, bond_calendar, coupon_days, held_by_account
from lodestar.domain.instruments import CouponStep, InstrumentSpec
from lodestar.domain.trades import TradeSpec

TODAY = date(2026, 12, 1)
TAX = Decimal("0.125")

BTP = InstrumentSpec(
    ticker="BTP-15NV31",
    isin="IT0005494239",
    name="BTP 15/11/2031",
    asset_class="govt_bond",
    bucket="P3",
    maturity=date(2031, 11, 15),
    coupon_kind="fixed",
    coupon_rate=Decimal("0.0315"),
    coupon_dates=("05-15", "11-15"),
)
BUND = InstrumentSpec(
    ticker="GERMANY-15FB32",
    isin="DE0001102580",
    name="Germany 15/02/2032",
    asset_class="govt_bond",
    bucket="P3",
    maturity=date(2032, 2, 15),
    coupon_kind="zero",
)


def bond(spec: InstrumentSpec, instrument_id: int = 1) -> Bond:
    return Bond(instrument_id, spec, TAX)


def held(nominal: str, instrument_id: int = 1, account: str = "Broker Orsa") -> Holding:
    return Holding(instrument_id, account, Decimal(nominal))


def trade(
    side: str, nominal: str, account: str = "Broker Orsa", instrument_id: int = 1
) -> TradeSpec:
    return TradeSpec(
        date=date(2026, 10, 29),
        instrument_id=instrument_id,
        side=side,
        quantity=Decimal(nominal),
        price=Decimal("97"),
        account=account,
    )


def test_coupon_days_fall_in_the_next_12_months_and_not_after_maturity() -> None:
    assert coupon_days(("05-15", "11-15"), TODAY, date(2031, 11, 15)) == [
        date(2027, 5, 15),
        date(2027, 11, 15),
    ]
    # the last coupon is paid on the maturity date; nothing after it
    assert coupon_days(("05-15", "11-15"), TODAY, date(2027, 5, 15)) == [date(2027, 5, 15)]


def test_a_coupon_today_counts_the_same_day_next_year_does_not() -> None:
    assert coupon_days(("12-01",), TODAY, date(2030, 12, 1)) == [date(2026, 12, 1)]


def test_a_29_february_coupon_falls_on_the_28th_in_other_years() -> None:
    assert coupon_days(("02-29",), TODAY, date(2030, 2, 28)) == [date(2027, 2, 28)]


def test_semi_annual_coupons_gross_and_net() -> None:
    calendar = bond_calendar([bond(BTP)], [held("10000")], TODAY)
    first = calendar.coupons[0]
    # 10,000 × 3.15% ÷ 2 = 157.50 gross; 12.5% tax 19.69 (half-even); 137.81 net
    assert (first.date, first.gross, first.net) == (
        date(2027, 5, 15),
        Decimal("157.50"),
        Decimal("137.81"),
    )
    assert len(calendar.coupons) == 2
    assert (calendar.gross_total, calendar.net_total) == (Decimal("315.00"), Decimal("275.62"))


def test_an_annual_coupon_is_the_whole_yearly_rate() -> None:
    annual = replace(BTP, coupon_dates=("11-15",))
    [coupon] = bond_calendar([bond(annual)], [held("2000")], TODAY).coupons
    assert (coupon.gross, coupon.net) == (Decimal("63.00"), Decimal("55.12"))


def test_holdings_on_two_accounts_are_added_up() -> None:
    holdings = [held("1000"), held("3000", account="Banca Aurora")]
    calendar = bond_calendar([bond(BTP)], holdings, TODAY)
    assert calendar.coupons[0].nominal == Decimal("4000")
    assert [h.account for h in calendar.maturities[0].holdings] == ["Banca Aurora", "Broker Orsa"]


def test_what_is_held_comes_from_the_trades_per_account() -> None:
    trades = [
        trade("buy", "5000"),
        trade("sell", "2000"),
        trade("buy", "1000", "Banca Aurora"),
        trade("buy", "1000", instrument_id=2),
        trade("sell", "1000", instrument_id=2),  # fully sold: not held
    ]
    assert held_by_account(trades) == [
        Holding(1, "Banca Aurora", Decimal("1000")),
        Holding(1, "Broker Orsa", Decimal("3000")),
    ]


def test_a_step_up_coupon_uses_the_rate_of_its_period() -> None:
    steps = (
        CouponStep(date(2024, 11, 15), Decimal("0.02")),
        CouponStep(date(2027, 5, 15), Decimal("0.03")),
    )
    step_up = replace(BTP, coupon_kind="step_up", coupon_rate=None, coupon_steps=steps)
    coupons = bond_calendar([bond(step_up)], [held("1000")], TODAY).coupons
    # the coupon on the step date still pays 2%; the next one 3%
    assert [(c.date, c.rate, c.gross) for c in coupons] == [
        (date(2027, 5, 15), Decimal("0.02"), Decimal("10.00")),
        (date(2027, 11, 15), Decimal("0.03"), Decimal("15.00")),
    ]


def test_a_zero_coupon_bond_has_a_maturity_and_no_coupons() -> None:
    calendar = bond_calendar([bond(BUND)], [held("1000")], TODAY)
    assert calendar.coupons == () and calendar.incomplete == ()
    [maturity] = calendar.maturities
    assert (maturity.date, maturity.days_left, maturity.matured) == (date(2032, 2, 15), 1902, False)


def test_a_bond_to_complete_is_listed_apart() -> None:
    to_complete = replace(BTP, coupon_kind=None, coupon_rate=None, coupon_dates=())
    calendar = bond_calendar([bond(to_complete)], [held("1000")], TODAY)
    assert calendar.coupons == ()
    assert [(i.instrument_id, i.name) for i in calendar.incomplete] == [(1, "BTP 15/11/2031")]
    assert len(calendar.maturities) == 1  # its maturity is still known


def test_a_matured_bond_still_held_is_flagged() -> None:
    old = replace(BTP, maturity=date(2026, 11, 15))
    calendar = bond_calendar([bond(old)], [held("1000")], TODAY)
    [maturity] = calendar.maturities
    assert (maturity.matured, maturity.days_left) == (True, -16)
    assert calendar.coupons == ()


def test_bonds_not_held_are_left_out() -> None:
    calendar = bond_calendar([bond(BTP), bond(BUND, 2)], [held("1000", instrument_id=2)], TODAY)
    assert [m.instrument_id for m in calendar.maturities] == [2]


def test_coupons_and_maturities_are_sorted_by_date() -> None:
    bund_fixed = replace(BUND, coupon_kind="fixed", coupon_rate=Decimal("0.02"),
                         coupon_dates=("02-15",))  # fmt: skip
    calendar = bond_calendar(
        [bond(bund_fixed, 2), bond(BTP)], [held("1000"), held("1000", instrument_id=2)], TODAY
    )
    assert [c.date for c in calendar.coupons] == [
        date(2027, 2, 15),
        date(2027, 5, 15),
        date(2027, 11, 15),
    ]
    assert [m.instrument_id for m in calendar.maturities] == [1, 2]
