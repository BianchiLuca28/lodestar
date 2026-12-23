"""Background jobs never get stuck on one item and never wipe or fill the wrong place (#260)."""

import shutil
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from lodestar.adapters.backup_folder import TargetMissing, backup_if_due, target_problem
from lodestar.adapters.db.engine import make_engine, migrate
from lodestar.adapters.db.instruments_repo import InstrumentRepository
from lodestar.adapters.db.prices_repo import PriceRepository
from lodestar.adapters.db.tables import Trade
from lodestar.adapters.embeddings import HashingEmbedder
from lodestar.adapters.receipt_store import FOLDER as PHOTOS
from lodestar.config.models import AppConfig
from lodestar.config.settings import Settings
from lodestar.domain.instruments import InstrumentSpec
from lodestar.jobs.prices import refresh_prices
from lodestar.main import create_app

TODAY = date(2026, 11, 30)
NOW = datetime(2026, 11, 30, 12, tzinfo=UTC)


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


# Backups


def a_database(tmp_path: Path) -> Path:
    db = tmp_path / "data" / "lodestar.db"
    migrate(db)
    return db


def test_a_backup_folder_on_a_missing_drive_is_not_created(tmp_path: Path) -> None:
    db = a_database(tmp_path)
    folder = tmp_path / "unplugged" / "Lodestar"  # its parent doesn't exist: no drive

    with pytest.raises(TargetMissing):
        backup_if_due(db, folder, NOW)

    assert not (tmp_path / "unplugged").exists()
    assert target_problem(folder) is not None
    assert target_problem(tmp_path / "backups") is None  # a new folder on a drive that's there


def test_health_reports_a_backup_target_whose_drive_is_missing(
    tmp_path: Path, example_config: AppConfig, settings: Settings
) -> None:
    missing = str(tmp_path / "unplugged" / "Lodestar")
    targets = [
        t.model_copy(update={"path": missing}) for t in example_config.settings.backup.targets
    ]
    backup = example_config.settings.backup.model_copy(update={"targets": targets})
    config = example_config.model_copy(
        update={"settings": example_config.settings.model_copy(update={"backup": backup})}
    )
    app = create_app(config, settings, HashingEmbedder(), {}, chat=None)
    with TestClient(app) as client:
        status = client.get("/api/health").json()["backup"]
    assert status["enabled"] is True
    assert "unplugged" in status["error"]
    assert not (tmp_path / "unplugged").exists()


def test_leftover_partial_files_are_removed_and_photos_arrive_whole(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = a_database(tmp_path)
    (db.parent / PHOTOS).mkdir()
    (db.parent / PHOTOS / "1-0.jpg").write_bytes(b"photo")
    folder = tmp_path / "backups"
    (folder / PHOTOS).mkdir(parents=True)
    (folder / "lodestar-20261101-120000.db.partial").write_bytes(b"half")
    (folder / PHOTOS / "9-0.jpg.partial").write_bytes(b"half")
    written: list[str] = []
    real = shutil.copy2

    def record(source: Path, target: Path) -> object:
        written.append(Path(target).name)
        return real(source, target)

    monkeypatch.setattr(shutil, "copy2", record)
    backup_if_due(db, folder, NOW)

    assert not list(folder.rglob("*.partial"))
    assert written == ["1-0.jpg.partial"]  # written aside, then renamed
    assert (folder / PHOTOS / "1-0.jpg").read_bytes() == b"photo"
