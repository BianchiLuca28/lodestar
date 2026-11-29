"""Daily closes from Yahoo Finance through the `yfinance` library (design §10, issue #98).

One of the few outbound calls Lodestar makes (design §9: price providers). Only EUR quotes
are accepted: the ledger is in euros and no exchange rates are kept.
"""

import math
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import yfinance

from lodestar.domain.prices import STEP

EURO = "EUR"


class NotInEuro(ValueError):
    """The symbol is quoted in another currency: pick its euro listing (e.g. VWCE.DE)."""


def closes_from(frame: Any, currency: str | None) -> list[tuple[date, Decimal]]:
    """The frame's closing prices as exact 4-decimal prices, one per trading day."""
    if currency is not None and currency != EURO:
        raise NotInEuro(f"quoted in {currency}, not {EURO}")
    closes: list[tuple[date, Decimal]] = []
    for stamp, close in frame["Close"].items():
        if close is None or math.isnan(close):
            continue
        closes.append((stamp.date(), Decimal(str(close)).quantize(STEP)))
    return closes


class YFinanceProvider:
    """Implements `domain.ports.PriceProvider`."""

    def daily_closes(self, symbol: str, start: date, end: date) -> list[tuple[date, Decimal]]:
        ticker = yfinance.Ticker(symbol)
        frame = ticker.history(
            start=start.isoformat(),
            end=(end + timedelta(days=1)).isoformat(),  # yfinance's end is exclusive
            interval="1d",
            auto_adjust=False,  # the price as quoted, not adjusted for dividends
            raise_errors=True,
        )
        currency = (ticker.history_metadata or {}).get("currency")
        return closes_from(frame, currency)
