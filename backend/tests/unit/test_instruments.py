"""Instrument rules (issues #97, #111): ISIN, price source, bond details, coupon kinds."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from lodestar.domain.errors import FieldError
from lodestar.domain.instruments import (
    CouponStep,
    InstrumentSpec,
    coupon_rate_on,
    is_valid_isin,
    tax_rate_of,
    validate_instrument,
)

BUCKETS = {"P1", "P2", "P3", "P4"}

VWCE = InstrumentSpec(
    ticker="VWCE",
    isin="IE00BK5BQT80",
    name="Vanguard FTSE All-World",
    asset_class="equity_etf",
    bucket="P4",
    price_provider="yfinance",
    price_symbol="VWCE.DE",
)

BTP = InstrumentSpec(
    ticker="BTP-15NV32",
    isin="IT0005494239",
    name="BTP 15/11/2032",
    asset_class="govt_bond",
    bucket="P3",
    price_provider="borsa_italiana",
    maturity=date(2032, 11, 15),
    coupon_kind="fixed",
    coupon_rate=Decimal("0.025"),
    coupon_dates=("05-15", "11-15"),
)

BUND_ZERO = InstrumentSpec(
    ticker="GERMANY-15FB32",
    isin="DE0001102580",
    name="Germany 15/02/2032",
    asset_class="govt_bond",
    bucket="P3",
    maturity=date(2032, 2, 15),
    coupon_kind="zero",
)

STEP_UP = replace(
    BTP,
    coupon_kind="step_up",
    coupon_rate=None,
    coupon_steps=(
        CouponStep(date(2026, 11, 15), Decimal("0.02")),
        CouponStep(date(2029, 11, 15), Decimal("0.03")),
    ),
)


def field_of(spec: InstrumentSpec) -> str:
    with pytest.raises(FieldError) as exc:
        validate_instrument(spec, BUCKETS)
    return f"{exc.value.field}:{exc.value.key}"


@pytest.mark.parametrize("isin", ["IE00BK5BQT80", "IT0005494239", "DE0001102580", "us0378331005"])
def test_valid_isins(isin: str) -> None:
    assert is_valid_isin(isin)


@pytest.mark.parametrize(
    "isin",
    ["IE00BK5BQT81", "IT0005494230", "IE00BK5BQT8", "1E00BK5BQT80", "IE00BK5BQT80X", ""],
)
def test_invalid_isins(isin: str) -> None:
    assert not is_valid_isin(isin)


def test_a_valid_instrument_is_normalised() -> None:
    spec = replace(VWCE, isin=" ie00bk5bqt80 ", ticker=" VWCE ", price_symbol=" VWCE.DE ")
    clean = validate_instrument(spec, BUCKETS)
    assert (clean.isin, clean.ticker, clean.price_symbol) == ("IE00BK5BQT80", "VWCE", "VWCE.DE")
    assert validate_instrument(BTP, BUCKETS) == BTP


def test_the_isin_and_bucket_are_checked() -> None:
    assert field_of(replace(VWCE, isin="IE00BK5BQT81")) == "isin:error.invalidIsin"
    assert field_of(replace(VWCE, bucket="P9")) == "bucket:error.unknownBucket"
    assert field_of(replace(VWCE, name="  ")) == "name:error.required"


def test_yfinance_needs_a_symbol_the_other_sources_none() -> None:
    assert field_of(replace(VWCE, price_symbol=None)) == "price_symbol:error.priceSymbolRequired"
    for provider in ("borsa_italiana", "manual"):
        clean = validate_instrument(replace(VWCE, price_provider=provider), BUCKETS)
        assert clean.price_symbol is None  # dropped: these use the ISIN or nothing


def test_a_bond_needs_a_maturity() -> None:
    assert field_of(replace(BTP, maturity=None)) == "maturity:error.maturityRequired"


def test_coupon_rate_and_dates_go_together() -> None:
    no_coupon = replace(BTP, coupon_kind=None, coupon_rate=None, coupon_dates=())
    assert validate_instrument(no_coupon, BUCKETS) == no_coupon  # not filled in yet
    assert field_of(replace(BTP, coupon_dates=())) == "coupon_dates:error.couponIncomplete"
    assert field_of(replace(BTP, coupon_rate=None)) == "coupon_rate:error.couponIncomplete"


@pytest.mark.parametrize("rate", ["0", "-0.01", "0.21"])
def test_the_coupon_rate_is_a_sensible_fraction(rate: str) -> None:
    assert (
        field_of(replace(BTP, coupon_rate=Decimal(rate))) == "coupon_rate:error.invalidCouponRate"
    )


@pytest.mark.parametrize("day", ["02-30", "13-01", "5-15", "15/05", "11-15 "])
def test_coupon_dates_are_real_month_day_pairs(day: str) -> None:
    spec = replace(BTP, coupon_dates=("05-15", day))
    assert field_of(spec) == "coupon_dates:error.invalidCouponDate"


def test_coupon_dates_are_sorted_and_unique() -> None:
    clean = validate_instrument(replace(BTP, coupon_dates=("11-15", "05-15", "11-15")), BUCKETS)
    assert clean.coupon_dates == ("05-15", "11-15")
    leap = validate_instrument(replace(BTP, coupon_dates=("02-29",)), BUCKETS)
    assert leap.coupon_dates == ("02-29",)


def test_bond_details_on_an_etf_are_refused() -> None:
    assert field_of(replace(VWCE, maturity=date(2030, 1, 1))) == "maturity:error.bondOnly"
    spec = replace(VWCE, coupon_rate=Decimal("0.02"), coupon_dates=("01-01",))
    assert field_of(spec) == "coupon_rate:error.bondOnly"
    assert field_of(replace(VWCE, coupon_kind="fixed")) == "coupon_kind:error.bondOnly"
    assert field_of(replace(VWCE, coupon_steps=STEP_UP.coupon_steps)) == (
        "coupon_steps:error.bondOnly"
    )


def test_a_bond_to_complete_has_no_coupon_details() -> None:
    to_complete = replace(BTP, coupon_kind=None)
    assert field_of(to_complete) == "coupon_kind:error.couponKindRequired"


def test_a_zero_coupon_bond_has_no_rate_dates_or_steps() -> None:
    assert validate_instrument(BUND_ZERO, BUCKETS) == BUND_ZERO
    rate = replace(BUND_ZERO, coupon_rate=Decimal("0.02"))
    assert field_of(rate) == "coupon_rate:error.notForCouponKind"
    assert field_of(replace(BUND_ZERO, coupon_dates=("02-15",))) == (
        "coupon_dates:error.notForCouponKind"
    )
    assert field_of(replace(BUND_ZERO, coupon_steps=STEP_UP.coupon_steps)) == (
        "coupon_steps:error.notForCouponKind"
    )


def test_a_fixed_bond_has_no_steps() -> None:
    spec = replace(BTP, coupon_steps=STEP_UP.coupon_steps)
    assert field_of(spec) == "coupon_steps:error.notForCouponKind"


def test_a_step_up_bond_has_steps_and_dates_but_no_single_rate() -> None:
    reversed_steps = replace(STEP_UP, coupon_steps=tuple(reversed(STEP_UP.coupon_steps)))
    assert validate_instrument(reversed_steps, BUCKETS) == STEP_UP  # steps sorted
    with_rate = replace(STEP_UP, coupon_rate=Decimal("0.02"))
    assert field_of(with_rate) == "coupon_rate:error.notForCouponKind"
    assert field_of(replace(STEP_UP, coupon_dates=())) == "coupon_dates:error.couponIncomplete"
    one_step = replace(STEP_UP, coupon_steps=STEP_UP.coupon_steps[:1])
    assert field_of(one_step) == "coupon_steps:error.stepsRequired"
    same_day = replace(STEP_UP, coupon_steps=(STEP_UP.coupon_steps[0],) * 2)
    assert field_of(same_day) == "coupon_steps:error.duplicateStep"
    too_high = (STEP_UP.coupon_steps[0], CouponStep(date(2029, 11, 15), Decimal("0.25")))
    assert field_of(replace(STEP_UP, coupon_steps=too_high)) == (
        "coupon_steps:error.invalidCouponRate"
    )


def test_a_fixed_coupon_pays_its_rate() -> None:
    assert coupon_rate_on(BTP, date(2027, 5, 15)) == Decimal("0.025")


def test_a_zero_coupon_or_incomplete_bond_pays_no_coupon() -> None:
    assert coupon_rate_on(BUND_ZERO, date(2027, 2, 15)) is None
    incomplete = replace(BTP, coupon_kind=None, coupon_rate=None, coupon_dates=())
    assert coupon_rate_on(incomplete, date(2027, 5, 15)) is None


def test_a_step_up_coupon_pays_the_rate_in_force_over_its_period() -> None:
    assert coupon_rate_on(STEP_UP, date(2027, 5, 15)) == Decimal("0.02")
    assert coupon_rate_on(STEP_UP, date(2030, 5, 15)) == Decimal("0.03")


def test_the_coupon_on_a_step_date_still_pays_the_old_rate() -> None:
    # it pays the interest accrued up to that day; the new rate starts accruing from it
    assert coupon_rate_on(STEP_UP, date(2029, 11, 15)) == Decimal("0.02")
    assert coupon_rate_on(STEP_UP, date(2029, 11, 16)) == Decimal("0.03")


def test_no_rate_before_the_first_step() -> None:
    assert coupon_rate_on(STEP_UP, date(2026, 11, 15)) is None


def test_the_tax_rate_follows_the_asset_class() -> None:
    assert tax_rate_of("govt_bond") == Decimal("0.125")
    assert tax_rate_of("equity_etf") == tax_rate_of("money_market_etf") == Decimal("0.26")
