"""Background jobs never get stuck on one item and never wipe or fill the wrong place (#260)."""

from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlmodel import Session

from lodestar.adapters.db.engine import make_engine, migrate
from lodestar.adapters.db.instruments_repo import InstrumentRepository
from lodestar.adapters.db.prices_repo import PriceRepository
from lodestar.adapters.db.tables import Trade
from lodestar.domain.instruments import InstrumentSpec
from lodestar.jobs.prices import refresh_prices

TODAY = date(2026, 11, 30)


def etf(ticker: str) -> InstrumentSpec:
    return InstrumentSpec(
        ticker=ticker,
        isin=f"IE00{ticker}00000"[:12],
        name=ticker,
        asset_class="equity_etf",
        bucket="P4",
        price_provider="yfinance",
        price_symbol=f"{ticker}.DE",
    )


class Provider:
    def daily_closes(self, symbol: str, start: date, end: date) -> list[tuple[date, Decimal]]:
        return [(date(2026, 11, 27), Decimal("100.00"))]


class SaveFailsOnce(PriceRepository):
    """Saving the first instrument's prices fails (a locked database, a disk error)."""

    failed = False

    def save(self, instrument_id: int, closes: list[tuple[date, Decimal]], source: str) -> int:
        if not self.failed:
            self.failed = True
            raise OSError("disk I/O error")
        return super().save(instrument_id, closes, source)


# Prices


def test_an_instrument_is_marked_attempted_only_after_its_price_is_saved(
    tmp_path: Path,
) -> None:
    db = tmp_path / "lodestar.db"
    migrate(db)
    engine = make_engine(db)
    instruments = InstrumentRepository(engine)
    first, second = instruments.add(etf("AAA")), instruments.add(etf("BBB"))
    with Session(engine) as session:
        for stored in (first, second):
            session.add(Trade(date=date(2026, 11, 25), instrument_id=stored.id, side="buy",
                              quantity="1", price="100", account="Broker Orsa"))  # fmt: skip
        session.commit()
    prices = SaveFailsOnce(engine)

    refresh_prices(instruments, prices, {"yfinance": Provider()}, TODAY)

    assert prices.attempted_on(first.id) is None  # not saved: retried at the next run
    assert prices.attempted_on(second.id) is not None  # one failure skips nothing else
    assert prices.newest(second.id) is not None
    refresh_prices(instruments, prices, {"yfinance": Provider()}, TODAY)
    assert prices.newest(first.id) is not None
