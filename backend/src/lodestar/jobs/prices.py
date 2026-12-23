"""Price catch-up (issues #98, #99): at startup and hourly, like backups, because the PC may be on
once a week. An instrument whose newest price is over a day old is fetched from the day
after it; the first fetch fills history from the first trade. A failing provider only logs:
the last price stays and the other instruments still refresh.
"""

import logging
from collections.abc import Mapping
from datetime import date

from lodestar.adapters.db.instruments_repo import InstrumentRepository
from lodestar.adapters.db.prices_repo import PriceRepository
from lodestar.domain.instruments import InstrumentSpec
from lodestar.domain.ports import PriceProvider
from lodestar.domain.prices import WITHOUT_TRADES, attempt_due, fetch_from

log = logging.getLogger(__name__)

YFINANCE = "yfinance"
BORSA_ITALIANA = "borsa_italiana"


def _key(spec: InstrumentSpec) -> str | None:
    """What the instrument's provider is asked for: the Yahoo symbol, or the ISIN."""
    if spec.price_provider == YFINANCE:
        return spec.price_symbol
    if spec.price_provider == BORSA_ITALIANA:
        return spec.isin
    return None  # manual


def refresh_prices(
    instruments: InstrumentRepository,
    prices: PriceRepository,
    providers: Mapping[str, PriceProvider],
    today: date,
    after_close: bool = True,
) -> int:
    """Fetches what is due for every instrument with an automatic price source, once a day
    at most each; returns the days written.

    Borsa Italiana's page shows only its latest price, the last trade: asked before the close
    it is still moving, so the page is asked once more after it (`after_close`, from 17:45
    Rome) and that price replaces the earlier one. yfinance gives daily closes: once a day."""
    written = 0
    for stored in instruments.all():
        spec = stored.spec
        key = _key(spec)
        provider = providers.get(spec.price_provider)
        if key is None or provider is None:
            continue
        if spec.price_provider == BORSA_ITALIANA:
            start: date | None = today - WITHOUT_TRADES  # any day: the page has one price
            closed = after_close
        else:
            start = fetch_from(prices.newest(stored.id), prices.first_trade(stored.id), today)
            closed = True
        if start is None or not attempt_due(prices.attempted_on(stored.id), today, closed):
            continue
        try:
            closes = provider.daily_closes(key, start, today)
            written += prices.save(stored.id, closes, spec.price_provider)
        except Exception as exc:  # one instrument's failure must not stop the others
            log.warning(
                "prices: %s for %s (%s) not fetched or not saved, kept the last price: %s",
                spec.price_provider,
                spec.name,
                key,
                exc,
            )
            continue
        # Only once its prices are saved (#260): a failure above leaves it due, so retried
        prices.mark_attempted(stored.id, today, closed)
    return written
