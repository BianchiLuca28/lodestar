"""Instrument prices (design §5 `prices`, issue #98): when to fetch, which one wins, staleness.

ETF prices are € per unit, bond prices % of nominal (design §5 `trades`). One price per
instrument per day; the user's own price for a day is never overwritten by a fetched one.
"""

from dataclasses import dataclass
from datetime import date, time, timedelta
from decimal import Decimal

from lodestar.domain.errors import FieldError

MANUAL = "manual"
STALE_AFTER = timedelta(days=7)
FRESH_FOR = timedelta(days=1)
WITHOUT_TRADES = timedelta(days=30)  # watchlist: enough history for a recent price
PLACES = 4  # bond prices like 98.4512
STEP = Decimal(1).scaleb(-PLACES)
MARKET_CLOSED_AT = time(17, 45)  # Rome: MOT and Xetra close at 17:30


def fetch_from(newest: date | None, first_trade: date | None, today: date) -> date | None:
    """The first day to fetch, or None when the newest price is at most a day old.

    The first fetch fills history from the first trade (or the last 30 days without one).
    """
    if newest is None:
        return first_trade or today - WITHOUT_TRADES
    if newest >= today - FRESH_FOR:
        return None
    return newest + timedelta(days=1)


@dataclass(frozen=True)
class Attempt:
    day: date
    after_close: bool  # made once the market had closed: the day's price was final


def attempt_due(last: Attempt | None, today: date, after_close: bool = True) -> bool:
    """Price pages are asked once a day at most, plus once more after the close when the day's
    attempt came before it (the page then showed a price still moving). An attempt that found
    nothing newer (a weekend) still counts; a failed one isn't recorded, so it is retried."""
    if last is None or last.day < today:
        return True
    return after_close and not last.after_close


def is_stale(price_date: date, today: date) -> bool:
    """Older than a week: shown as not up to date."""
    return today - price_date > STALE_AFTER


def replaces(new_source: str, existing_source: str) -> bool:
    """Whether a price for a day may overwrite the one already stored for that day."""
    return new_source == MANUAL or existing_source != MANUAL


def validate_manual_price(price: Decimal, day: date, today: date) -> Decimal:
    if price <= 0 or price != price.quantize(STEP):
        raise FieldError(
            "error.invalidPrice", "price", f"a positive price, {PLACES} decimals at most"
        )
    if day > today:
        raise FieldError("error.futureDate", "date", "a price can't be in the future")
    return price
