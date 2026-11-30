"""The price catch-up job with a fake provider: no network (issue #98)."""

import logging
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session

from lodestar.adapters.db.engine import make_engine, migrate
from lodestar.adapters.db.instruments_repo import InstrumentRepository
from lodestar.adapters.db.prices_repo import PriceRepository
from lodestar.adapters.db.tables import Trade
from lodestar.adapters.embeddings import HashingEmbedder
from lodestar.adapters.prices.borsa_italiana import LayoutChanged
from lodestar.config.models import AppConfig
from lodestar.config.settings import Settings
from lodestar.domain.instruments import InstrumentSpec
from lodestar.jobs.prices import refresh_prices
from lodestar.main import create_app

TODAY = date(2026, 11, 30)
NEXT_DAY = date(2026, 12, 1)

VWCE = InstrumentSpec(
    ticker="VWCE",
    isin="IE00BK5BQT80",
    name="Vanguard FTSE All-World",
    asset_class="equity_etf",
    bucket="P4",
    price_provider="yfinance",
    price_symbol="VWCE.DE",
)
XEON = InstrumentSpec(
    ticker="XEON",
    isin="LU0290358497",
    name="Xtrackers EUR Overnight",
    asset_class="money_market_etf",
    bucket="P2",
    price_provider="yfinance",
    price_symbol="XEON.DE",
)
BTP = InstrumentSpec(
    ticker="BTP",
    isin="IT0005494239",
    name="BTP 15/11/2032",
    asset_class="govt_bond",
    bucket="P3",
    price_provider="manual",
    maturity=date(2032, 11, 15),
)


class FakeProvider:
    def __init__(
        self, closes: dict[str, list[tuple[date, Decimal]]], broken: frozenset[str] = frozenset()
    ):
        self.closes = closes
        self.broken = broken
        self.asked: list[tuple[str, date, date]] = []

    def daily_closes(self, symbol: str, start: date, end: date) -> list[tuple[date, Decimal]]:
        self.asked.append((symbol, start, end))
        if symbol in self.broken:
            raise ConnectionError("Yahoo is down")
        return [(d, p) for d, p in self.closes.get(symbol, []) if start <= d <= end]


@pytest.fixture
def engine(tmp_path: Path) -> Engine:
    db = tmp_path / "lodestar.db"
    migrate(db)
    return make_engine(db)


def buy(engine: Engine, instrument_id: int, day: date) -> None:
    with Session(engine) as session:
        session.add(
            Trade(
                date=day,
                instrument_id=instrument_id,
                side="buy",
                quantity="10",
                price="100",
                account="Broker Orsa",
            )
        )
        session.commit()


def test_the_first_run_fills_history_from_the_first_trade(engine: Engine) -> None:
    vwce = InstrumentRepository(engine).add(VWCE)
    buy(engine, vwce.id, date(2026, 11, 25))
    provider = FakeProvider(
        {
            "VWCE.DE": [
                (date(2026, 11, 24), Decimal("140.00")),  # before the first trade
                (date(2026, 11, 25), Decimal("141.10")),
                (date(2026, 11, 27), Decimal("142.3456")),
            ]
        }
    )
    refresh_prices(
        InstrumentRepository(engine), PriceRepository(engine), {"yfinance": provider}, TODAY
    )

    assert provider.asked == [("VWCE.DE", date(2026, 11, 25), TODAY)]
    last = PriceRepository(engine).latest()[vwce.id]
    assert (last.date, last.price, last.source) == (
        date(2026, 11, 27),
        Decimal("142.3456"),
        "yfinance",
    )
    assert PriceRepository(engine).count(vwce.id) == 2


def test_a_watchlist_instrument_gets_the_last_30_days(engine: Engine) -> None:
    InstrumentRepository(engine).add(VWCE)
    provider = FakeProvider({})
    refresh_prices(
        InstrumentRepository(engine), PriceRepository(engine), {"yfinance": provider}, TODAY
    )
    assert provider.asked == [("VWCE.DE", date(2026, 10, 31), TODAY)]


def test_only_yfinance_instruments_are_fetched_and_fresh_ones_are_skipped(
    engine: Engine,
) -> None:
    instruments = InstrumentRepository(engine)
    vwce = instruments.add(VWCE)
    instruments.add(BTP)  # manual: never fetched
    PriceRepository(engine).save(vwce.id, [(date(2026, 11, 29), Decimal("1"))], "yfinance")
    provider = FakeProvider({})
    refresh_prices(instruments, PriceRepository(engine), {"yfinance": provider}, TODAY)
    assert provider.asked == []


def test_a_failing_provider_logs_keeps_the_last_price_and_spares_the_others(
    engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    instruments = InstrumentRepository(engine)
    vwce = instruments.add(VWCE)
    xeon = instruments.add(XEON)
    prices = PriceRepository(engine)
    prices.save(vwce.id, [(date(2026, 11, 20), Decimal("139.00"))], "yfinance")
    provider = FakeProvider(
        {"XEON.DE": [(date(2026, 11, 27), Decimal("150.12"))]}, broken={"VWCE.DE"}
    )
    with caplog.at_level(logging.WARNING):
        refresh_prices(instruments, prices, {"yfinance": provider}, TODAY)

    assert "VWCE.DE" in caplog.text
    latest = prices.latest()
    assert latest[vwce.id].price == Decimal("139.00")  # kept
    assert latest[xeon.id].price == Decimal("150.12")  # the other one still refreshed


def test_a_fetched_price_never_overwrites_a_manual_one(engine: Engine) -> None:
    vwce = InstrumentRepository(engine).add(VWCE)
    prices = PriceRepository(engine)
    prices.save(vwce.id, [(date(2026, 11, 27), Decimal("141.00"))], "manual")
    prices.save(vwce.id, [(date(2026, 11, 27), Decimal("142.00"))], "yfinance")
    assert prices.latest()[vwce.id].price == Decimal("141.00")
    prices.save(vwce.id, [(date(2026, 11, 27), Decimal("143.00"))], "manual")
    assert prices.latest()[vwce.id].price == Decimal("143.00")  # the user corrects themselves
    assert prices.count(vwce.id) == 1


def test_app_startup_catches_up_with_prices(
    example_config: AppConfig, settings: Settings, tmp_path: Path
) -> None:
    import time

    provider = FakeProvider({"VWCE.DE": [(date(2026, 11, 27), Decimal("142.00"))]})
    app = create_app(example_config, settings, HashingEmbedder(), {"yfinance": provider})
    vwce = InstrumentRepository(app.state.engine).add(VWCE)
    with TestClient(app):
        deadline = time.monotonic() + 5
        while not PriceRepository(app.state.engine).latest() and time.monotonic() < deadline:
            time.sleep(0.05)
    assert provider.asked and provider.asked[0][0] == "VWCE.DE"
    assert PriceRepository(app.state.engine).latest()[vwce.id].price == Decimal("142.00")


# Once a day at most (issue #99)


def test_after_a_successful_attempt_no_other_that_day(engine: Engine) -> None:
    InstrumentRepository(engine).add(VWCE)
    provider = FakeProvider({})  # a weekend: no new close
    for _ in range(3):  # the hourly cycle
        refresh_prices(
            InstrumentRepository(engine), PriceRepository(engine), {"yfinance": provider}, TODAY
        )
    assert len(provider.asked) == 1
    refresh_prices(
        InstrumentRepository(engine), PriceRepository(engine), {"yfinance": provider}, NEXT_DAY
    )
    assert len(provider.asked) == 2


def test_a_failed_attempt_is_retried_next_cycle(engine: Engine) -> None:
    InstrumentRepository(engine).add(VWCE)
    provider = FakeProvider({}, broken=frozenset({"VWCE.DE"}))
    refresh_prices(
        InstrumentRepository(engine), PriceRepository(engine), {"yfinance": provider}, TODAY
    )
    refresh_prices(
        InstrumentRepository(engine), PriceRepository(engine), {"yfinance": provider}, TODAY
    )
    assert len(provider.asked) == 2


# Bonds from Borsa Italiana (issue #99)


def test_a_bond_is_asked_by_isin_and_its_price_records_the_source(engine: Engine) -> None:
    bond = InstrumentRepository(engine).add(replace(BTP, price_provider="borsa_italiana"))
    provider = FakeProvider({BTP.isin: [(date(2026, 11, 27), Decimal("92.8900"))]})
    refresh_prices(
        InstrumentRepository(engine), PriceRepository(engine), {"borsa_italiana": provider}, TODAY
    )
    assert provider.asked[0][0] == BTP.isin
    last = PriceRepository(engine).latest()[bond.id]
    assert (last.price, last.source) == (Decimal("92.8900"), "borsa_italiana")


def test_a_bond_is_asked_again_after_the_close_and_its_closing_price_replaces_the_days(
    engine: Engine,
) -> None:
    bond = InstrumentRepository(engine).add(replace(BTP, price_provider="borsa_italiana"))
    page = FakeProvider({BTP.isin: [(TODAY, Decimal("92.7000"))]})  # mid-morning last trade

    def run(after_close: bool) -> None:
        refresh_prices(
            InstrumentRepository(engine),
            PriceRepository(engine),
            {"borsa_italiana": page},
            TODAY,
            after_close=after_close,
        )

    run(after_close=False)
    run(after_close=False)  # the hourly cycle: once before the close
    assert len(page.asked) == 1
    page.closes[BTP.isin] = [(TODAY, Decimal("93.1200"))]  # 17:24, the day's last trade
    run(after_close=True)
    run(after_close=True)  # and once after it
    assert len(page.asked) == 2
    assert PriceRepository(engine).latest()[bond.id].price == Decimal("93.1200")


def test_a_bond_priced_yesterday_is_asked_today(engine: Engine) -> None:
    InstrumentRepository(engine).add(replace(BTP, price_provider="borsa_italiana"))
    page = FakeProvider({BTP.isin: [(TODAY - timedelta(days=1), Decimal("92.8900"))]})
    refresh_prices(
        InstrumentRepository(engine), PriceRepository(engine), {"borsa_italiana": page}, TODAY
    )
    refresh_prices(
        InstrumentRepository(engine), PriceRepository(engine), {"borsa_italiana": page}, NEXT_DAY
    )
    assert len(page.asked) == 2  # a day-old price doesn't stop the next day's last trade


def test_a_changed_layout_logs_why_and_stores_nothing(
    engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    class ChangedPage:
        def daily_closes(self, symbol: str, start: date, end: date) -> list[tuple[date, Decimal]]:
            raise LayoutChanged("no reference nor official price: layout changed")

    bond = InstrumentRepository(engine).add(replace(BTP, price_provider="borsa_italiana"))
    with caplog.at_level(logging.WARNING):
        refresh_prices(
            InstrumentRepository(engine),
            PriceRepository(engine),
            {"borsa_italiana": ChangedPage()},
            TODAY,
        )
    assert "BTP 15/11/2032" in caplog.text and "layout changed" in caplog.text
    assert bond.id not in PriceRepository(engine).latest()
