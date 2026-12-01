"""What makes an instrument valid (issues #97, #111, design §5 `instruments`, CONTEXT.md →
Instrument, Coupon kind).

An instrument has an ISIN (checked, digit included), a bucket from config, a price source
(CONTEXT.md → Price source) and, for government bonds only, a maturity and its coupon: fixed
(one yearly rate), zero (none) or step-up (rates rising from set dates), or not filled in yet.
"""

import re
from collections.abc import Collection
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from typing import Literal

from lodestar.domain.errors import FieldError

AssetClass = Literal["equity_etf", "money_market_etf", "govt_bond"]
PriceProvider = Literal["yfinance", "borsa_italiana", "manual"]
CouponKind = Literal["fixed", "zero", "step_up"]
ASSET_CLASSES: tuple[AssetClass, ...] = ("equity_etf", "money_market_etf", "govt_bond")
PRICE_PROVIDERS: tuple[PriceProvider, ...] = ("yfinance", "borsa_italiana", "manual")

BOND: AssetClass = "govt_bond"
BOND_TAX = Decimal("0.125")  # Italian and white-list government bonds
FUND_TAX = Decimal("0.26")  # ETFs
MAX_COUPON_RATE = Decimal("0.20")

ISIN = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
MONTH_DAY = re.compile(r"^(\d{2})-(\d{2})$")
LEAP_YEAR = 2024  # to accept 29 February as a coupon day
MIN_STEPS = 2


@dataclass(frozen=True, order=True)
class CouponStep:
    """From `start`, a step-up bond's coupons accrue at `rate` (a yearly fraction)."""

    start: date
    rate: Decimal


@dataclass(frozen=True)
class InstrumentSpec:
    ticker: str | None
    isin: str
    name: str
    asset_class: AssetClass
    bucket: str
    price_provider: PriceProvider = "manual"
    price_symbol: str | None = None  # yfinance only, e.g. "VWCE.DE"
    maturity: date | None = None  # bonds only
    coupon_kind: CouponKind | None = None  # bonds only; None: not filled in yet
    coupon_rate: Decimal | None = None  # fixed only; a yearly fraction: 0.025 is 2.5%
    coupon_dates: tuple[str, ...] = ()  # fixed and step-up; "MM-DD", sorted
    coupon_steps: tuple[CouponStep, ...] = ()  # step-up only; by start date


def tax_rate_of(asset_class: AssetClass) -> Decimal:
    return BOND_TAX if asset_class == BOND else FUND_TAX


def is_valid_isin(isin: str) -> bool:
    """ISO 6166: two letters, nine letters or digits, a Luhn check digit."""
    text = isin.strip().upper()
    if not ISIN.match(text):
        return False
    digits = "".join(str(int(ch, 36)) for ch in text)  # A=10 … Z=35
    total = 0
    for index, ch in enumerate(reversed(digits)):
        value = int(ch) * (2 if index % 2 else 1)
        total += value - 9 if value > 9 else value
    return total % 10 == 0


def _clean(text: str | None) -> str | None:
    stripped = (text or "").strip()
    return stripped or None


def _coupon_dates(days: Collection[str]) -> tuple[str, ...]:
    for day in days:
        match = MONTH_DAY.match(day)
        try:
            if not match:
                raise ValueError(day)
            date(LEAP_YEAR, int(match[1]), int(match[2]))
        except ValueError as exc:
            raise FieldError(
                "error.invalidCouponDate", "coupon_dates", f"not a month-day: {day!r}"
            ) from exc
    return tuple(sorted(set(days)))


def _refuse(spec: InstrumentSpec, fields: Collection[str], key: str, why: str) -> None:
    for field in fields:
        if getattr(spec, field):
            raise FieldError(key, field, f"{field} {why}")


def _valid_rate(rate: Decimal, field: str) -> None:
    if not 0 < rate <= MAX_COUPON_RATE:
        raise FieldError("error.invalidCouponRate", field, "a yearly rate up to 20%")


def _coupon_steps(steps: Collection[CouponStep]) -> tuple[CouponStep, ...]:
    if len(steps) < MIN_STEPS:
        raise FieldError("error.stepsRequired", "coupon_steps", "a step-up needs two steps")
    if len({step.start for step in steps}) != len(steps):
        raise FieldError("error.duplicateStep", "coupon_steps", "two steps on one day")
    for step in steps:
        _valid_rate(step.rate, "coupon_steps")
    return tuple(sorted(steps))


def _bond_details(spec: InstrumentSpec) -> InstrumentSpec:
    coupon = ("coupon_rate", "coupon_dates", "coupon_steps")
    if spec.asset_class != BOND:
        _refuse(spec, ("maturity", "coupon_kind", *coupon), "error.bondOnly", "is for bonds only")
        return spec
    if spec.maturity is None:
        raise FieldError("error.maturityRequired", "maturity", "a bond needs its maturity")
    if spec.coupon_kind is None:
        if any(getattr(spec, field) for field in coupon):
            raise FieldError("error.couponKindRequired", "coupon_kind", "which coupon kind?")
        return spec
    if spec.coupon_kind == "zero":
        _refuse(spec, coupon, "error.notForCouponKind", "is not for a zero-coupon bond")
        return spec
    if spec.coupon_kind == "fixed":
        _refuse(spec, ("coupon_steps",), "error.notForCouponKind", "is for step-up bonds only")
        if spec.coupon_rate is None:
            raise FieldError("error.couponIncomplete", "coupon_rate", "a fixed coupon's rate")
        _valid_rate(spec.coupon_rate, "coupon_rate")
        steps: tuple[CouponStep, ...] = ()
    else:  # step_up
        _refuse(spec, ("coupon_rate",), "error.notForCouponKind", "is in the steps")
        steps = _coupon_steps(spec.coupon_steps)
    if not spec.coupon_dates:
        raise FieldError("error.couponIncomplete", "coupon_dates", "a coupon needs its dates")
    return replace(spec, coupon_dates=_coupon_dates(spec.coupon_dates), coupon_steps=steps)


def coupon_rate_on(spec: InstrumentSpec, day: date) -> Decimal | None:
    """The yearly rate of the coupon paid on `day`: none for a zero-coupon bond, a bond not
    filled in yet, or a step-up before its first step. A coupon pays the interest accrued over
    the period ending on its day, so a coupon on a step's start date still pays the old rate."""
    if spec.coupon_kind == "fixed":
        return spec.coupon_rate
    if spec.coupon_kind == "step_up":
        accrued = [step.rate for step in spec.coupon_steps if step.start < day]
        return accrued[-1] if accrued else None
    return None


def validate_instrument(spec: InstrumentSpec, buckets: Collection[str]) -> InstrumentSpec:
    """The instrument trimmed and normalised, or a FieldError naming the first bad field."""
    name = _clean(spec.name)
    if name is None:
        raise FieldError("error.required", "name", "the name is required")
    isin = spec.isin.strip().upper()
    if not is_valid_isin(isin):
        raise FieldError("error.invalidIsin", "isin", f"not a valid ISIN: {spec.isin!r}")
    if spec.bucket not in buckets:
        raise FieldError("error.unknownBucket", "bucket", f"unknown bucket {spec.bucket!r}")
    symbol = _clean(spec.price_symbol) if spec.price_provider == "yfinance" else None
    if spec.price_provider == "yfinance" and symbol is None:
        raise FieldError("error.priceSymbolRequired", "price_symbol", "yfinance needs its symbol")
    clean = replace(spec, ticker=_clean(spec.ticker), isin=isin, name=name, price_symbol=symbol)
    return _bond_details(clean)
