"""Background jobs never get stuck on one item and never wipe or fill the wrong place (#260)."""

import shutil
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from lodestar.adapters.backup_folder import TargetMissing, backup_if_due, target_problem
from lodestar.adapters.db.engine import make_engine, migrate
from lodestar.adapters.db.instruments_repo import InstrumentRepository
from lodestar.adapters.db.knowledge_index import KnowledgeIndex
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
MakePdf = Callable[[list[list[str]]], bytes]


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


# Knowledge index

CHAPTER = [
    "1. Il fondo emergenza",
    "Il fondo emergenza copre sei mesi di spese essenziali.",
    "Si tiene su un conto deposito, sempre disponibile.",
]
LATER = datetime(2026, 11, 30, 12, tzinfo=UTC)


@pytest.fixture
def knowledge(tmp_path: Path) -> Path:
    folder = tmp_path / "knowledge"
    folder.mkdir()
    return folder


@pytest.fixture
def index(tmp_path: Path) -> KnowledgeIndex:
    db = tmp_path / "data" / "lodestar.db"
    migrate(db)
    return KnowledgeIndex(db, HashingEmbedder(), "bge-m3")


class Ocr:
    """Reads a scan; raises on the calls listed in `fail_on` (1-based), as a timeout would."""

    def __init__(self, fail_on: set[int] | None = None, always: bool = False) -> None:
        self.calls = 0
        self.fail_on = fail_on or set()
        self.always = always

    def __call__(self, image: bytes) -> str:
        self.calls += 1
        if self.always or self.calls in self.fail_on:
            raise TimeoutError("the OCR model took too long")
        return f"Testo della pagina scansionata numero {self.calls}, letto dal modello."


def test_a_file_that_fails_is_recorded_and_the_others_are_indexed(
    index: KnowledgeIndex, knowledge: Path, text_pdf: MakePdf
) -> None:
    (knowledge / "a-scansione.pdf").write_bytes(text_pdf([CHAPTER, []]))
    (knowledge / "b-note.md").write_text("# Note\n\nIl fondo emergenza va tenuto liquido.\n")

    report = index.sync(knowledge, Ocr(always=True), now=LATER)

    assert (report.indexed, report.failed) == (["b-note.md"], ["a-scansione.pdf"])
    files = {f.path: f for f in index.files(knowledge)}
    failed = files["a-scansione.pdf"]
    assert failed.error == "failed" and failed.failure is not None
    assert "took too long" in failed.failure
    assert failed.attempts == 1 and failed.retry_at == LATER + timedelta(hours=1)
    assert files["b-note.md"].error is None and files["b-note.md"].chunks > 0


def test_a_failed_file_waits_longer_after_each_failure(
    index: KnowledgeIndex, knowledge: Path, text_pdf: MakePdf
) -> None:
    (knowledge / "scansione.pdf").write_bytes(text_pdf([CHAPTER, []]))
    ocr = Ocr(always=True)
    index.sync(knowledge, ocr, now=LATER)

    assert index.sync(knowledge, ocr, now=LATER + timedelta(minutes=59)).failed == []
    assert ocr.calls == 1  # still waiting: not tried
    index.sync(knowledge, ocr, now=LATER + timedelta(hours=1))
    (file,) = index.files(knowledge)
    assert (file.attempts, file.retry_at) == (2, LATER + timedelta(hours=3))  # waits 2 h now

    waits = []
    when = LATER + timedelta(days=30)
    for _ in range(8):
        index.sync(knowledge, ocr, now=when)
        (file,) = index.files(knowledge)
        assert file.retry_at is not None
        waits.append(file.retry_at - when)
        when = file.retry_at
    assert waits[:3] == [timedelta(hours=4), timedelta(hours=8), timedelta(hours=16)]
    assert waits[3:] == [timedelta(hours=24)] * 5  # a day at most


def test_a_changed_file_is_retried_at_once(
    index: KnowledgeIndex, knowledge: Path, text_pdf: MakePdf
) -> None:
    path = knowledge / "scansione.pdf"
    path.write_bytes(text_pdf([CHAPTER, []]))
    index.sync(knowledge, Ocr(always=True), now=LATER)

    path.write_bytes(text_pdf([CHAPTER, CHAPTER]))  # now with a text layer
    report = index.sync(knowledge, Ocr(always=True), now=LATER + timedelta(minutes=5))
    assert report.indexed == ["scansione.pdf"]
    (file,) = index.files(knowledge)
    assert (file.error, file.attempts, file.retry_at) == (None, 0, None)


def test_a_file_indexed_before_keeps_its_passages_when_a_retry_fails(
    index: KnowledgeIndex, knowledge: Path, text_pdf: MakePdf
) -> None:
    (knowledge / "misto.pdf").write_bytes(text_pdf([CHAPTER, []]))
    index.sync(knowledge, now=LATER)  # no OCR model yet: page 2 left unread
    chunks = index.chunk_texts()

    index.sync(knowledge, Ocr(always=True), now=LATER)  # an OCR model now, but it fails
    (file,) = index.files(knowledge)
    assert file.error == "failed" and file.unread_pages == 1
    assert index.chunk_texts() == chunks


def test_the_model_being_unreachable_stops_the_run_without_counting(
    index: KnowledgeIndex, knowledge: Path, text_pdf: MakePdf
) -> None:
    (knowledge / "scansione.pdf").write_bytes(text_pdf([CHAPTER, []]))

    def down(image: bytes) -> str:
        raise ConnectionError("Ollama is not running")

    with pytest.raises(ConnectionError):
        index.sync(knowledge, down, now=LATER)
    (file,) = index.files(knowledge)
    assert file.indexed_at is None  # nothing recorded: tried again at the next run


def test_an_interrupted_scan_resumes_from_the_page_it_stopped_at(
    index: KnowledgeIndex, knowledge: Path, text_pdf: MakePdf
) -> None:
    (knowledge / "scansione.pdf").write_bytes(text_pdf([CHAPTER, [], [], [], []]))
    first = Ocr(fail_on={3})  # pages 2 and 3 read, page 4 fails

    index.sync(knowledge, first, now=LATER)
    assert first.calls == 3

    second = Ocr()
    report = index.sync(knowledge, second, now=LATER + timedelta(hours=1))
    assert report.indexed == ["scansione.pdf"]
    assert second.calls == 2  # only pages 4 and 5; 2 and 3 came from the cache
    (file,) = index.files(knowledge)
    assert (file.pages, file.unread_pages, file.error) == (5, 0, None)
    assert any("numero 1" in text for text in index.chunk_texts())  # page 2, cached

    index.sync(knowledge, Ocr(), now=LATER + timedelta(hours=2))  # cache kept for the file
    renamed = knowledge / "rinominato.pdf"
    (knowledge / "scansione.pdf").rename(renamed)
    third = Ocr()
    index.sync(knowledge, third, now=LATER + timedelta(hours=3))
    assert third.calls == 0  # same content under a new name: read from the cache


def test_a_missing_folder_leaves_the_index_intact(
    index: KnowledgeIndex, knowledge: Path, text_pdf: MakePdf
) -> None:
    (knowledge / "capitolo.pdf").write_bytes(text_pdf([CHAPTER]))
    index.sync(knowledge, now=LATER)
    chunks = index.chunk_texts()
    shutil.rmtree(knowledge)  # an unmounted volume

    report = index.sync(knowledge, now=LATER)

    assert report.folder_missing and report.removed == []
    assert index.chunk_texts() == chunks


def test_an_empty_folder_leaves_the_index_intact(
    index: KnowledgeIndex, knowledge: Path, text_pdf: MakePdf
) -> None:
    (knowledge / "capitolo.pdf").write_bytes(text_pdf([CHAPTER]))
    index.sync(knowledge, now=LATER)
    (knowledge / "capitolo.pdf").unlink()
    (knowledge / "README.md").write_text("# Knowledge\n")  # what an empty mount point keeps

    report = index.sync(knowledge, now=LATER)

    assert report.folder_missing and report.removed == []
    assert index.chunk_texts() != []


def test_a_file_removed_from_a_folder_still_there_is_removed(
    index: KnowledgeIndex, knowledge: Path, text_pdf: MakePdf
) -> None:
    (knowledge / "uno.pdf").write_bytes(text_pdf([CHAPTER]))
    (knowledge / "due.md").write_text("# Due\n\nIl fondo emergenza va tenuto liquido.\n")
    index.sync(knowledge, now=LATER)
    (knowledge / "uno.pdf").unlink()

    report = index.sync(knowledge, now=LATER)
    assert (report.folder_missing, report.removed) == (False, ["uno.pdf"])


def test_clear_empties_the_index_on_purpose(
    index: KnowledgeIndex, knowledge: Path, text_pdf: MakePdf
) -> None:
    (knowledge / "capitolo.pdf").write_bytes(text_pdf([CHAPTER]))
    index.sync(knowledge, now=LATER)
    index.clear()
    assert index.chunk_texts() == [] and index.files(knowledge)[0].indexed_at is None
