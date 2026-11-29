"""Price catch-up (issue #98): at startup and hourly, like backups, because the PC may be on
once a week. An instrument whose newest price is over a day old is fetched from the day
after it; the first fetch fills history from the first trade. A failing provider only logs:
the last price stays and the other instruments still refresh.
"""

import logging
from datetime import date

from lodestar.adapters.db.instruments_repo import InstrumentRepository
from lodestar.adapters.db.prices_repo import PriceRepository
from lodestar.domain.ports import PriceProvider
from lodestar.domain.prices import fetch_from

log = logging.getLogger(__name__)

YFINANCE = "yfinance"


def refresh_prices(
    instruments: InstrumentRepository,
    prices: PriceRepository,
    provider: PriceProvider,
    today: date,
) -> int:
    """Fetches what is due for every yfinance instrument; returns the days written."""
    written = 0
    for stored in instruments.all():
        spec = stored.spec
        if spec.price_provider != YFINANCE or not spec.price_symbol:
            continue
        start = fetch_from(prices.newest(stored.id), prices.first_trade(stored.id), today)
        if start is None:
            continue
        try:
            closes = provider.daily_closes(spec.price_symbol, start, today)
        except Exception:  # one instrument's failure must not stop the others
            log.warning("prices: %s (%s) not fetched", spec.price_symbol, spec.name, exc_info=True)
            continue
        written += prices.save(stored.id, closes, YFINANCE)
    return written
