"""What makes an instrument valid (issue #97, design §5 `instruments`, CONTEXT.md → Instrument).

An instrument has an ISIN (checked, digit included), a bucket from config, a price source
(CONTEXT.md → Price source) and, for government bonds only, a maturity and its coupon.
"""

import re
from collections.abc import Collection
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from typing import Literal

from lodestar.domain.errors import FieldError

AssetClass = Literal["equity_etf", "money_market_etf", "govt_bond"]
PriceProvider = Literal["yfinance", "tradegate", "borsa_italiana", "manual"]
ASSET_CLASSES: tuple[AssetClass, ...] = ("equity_etf", "money_market_etf", "govt_bond")
PRICE_PROVIDERS: tuple[PriceProvider, ...] = ("yfinance", "tradegate", "borsa_italiana", "manual")

BOND: AssetClass = "govt_bond"
BOND_TAX = Decimal("0.125")  # Italian and white-list government bonds
FUND_TAX = Decimal("0.26")  # ETFs
MAX_COUPON_RATE = Decimal("0.20")

ISIN = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
MONTH_DAY = re.compile(r"^(\d{2})-(\d{2})$")
LEAP_YEAR = 2024  # to accept 29 February as a coupon day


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
    coupon_rate: Decimal | None = None  # bonds only; a yearly fraction: 0.025 is 2.5%
    coupon_dates: tuple[str, ...] = ()  # bonds only; "MM-DD", sorted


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


def _bond_details(spec: InstrumentSpec) -> InstrumentSpec:
    if spec.asset_class != BOND:
        for field, value in (
            ("maturity", spec.maturity),
            ("coupon_rate", spec.coupon_rate),
            ("coupon_dates", spec.coupon_dates),
        ):
            if value:
                raise FieldError("error.bondOnly", field, f"{field} is for bonds only")
        return spec
    if spec.maturity is None:
        raise FieldError("error.maturityRequired", "maturity", "a bond needs its maturity")
    if spec.coupon_rate is None and spec.coupon_dates:
        raise FieldError("error.couponIncomplete", "coupon_rate", "coupon dates without a rate")
    if spec.coupon_rate is not None and not spec.coupon_dates:
        raise FieldError("error.couponIncomplete", "coupon_dates", "a rate without coupon dates")
    if spec.coupon_rate is not None and not 0 < spec.coupon_rate <= MAX_COUPON_RATE:
        raise FieldError("error.invalidCouponRate", "coupon_rate", "a yearly rate up to 20%")
    return replace(spec, coupon_dates=_coupon_dates(spec.coupon_dates))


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
