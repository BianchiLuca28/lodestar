"""Instrument rules (issue #97): ISIN, price source, bond details."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from lodestar.domain.errors import FieldError
from lodestar.domain.instruments import (
    InstrumentSpec,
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
    coupon_rate=Decimal("0.025"),
    coupon_dates=("05-15", "11-15"),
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
    for provider in ("tradegate", "borsa_italiana", "manual"):
        clean = validate_instrument(replace(VWCE, price_provider=provider), BUCKETS)
        assert clean.price_symbol is None  # dropped: these use the ISIN or nothing


def test_a_bond_needs_a_maturity() -> None:
    assert field_of(replace(BTP, maturity=None)) == "maturity:error.maturityRequired"


def test_coupon_rate_and_dates_go_together() -> None:
    no_coupon = replace(BTP, coupon_rate=None, coupon_dates=())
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


def test_the_tax_rate_follows_the_asset_class() -> None:
    assert tax_rate_of("govt_bond") == Decimal("0.125")
    assert tax_rate_of("equity_etf") == tax_rate_of("money_market_etf") == Decimal("0.26")
