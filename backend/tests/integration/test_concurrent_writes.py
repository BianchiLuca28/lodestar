"""Two writers at once, and a busy database (#251)."""

import contextlib
import sqlite3
import threading
import time
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from sqlmodel import Session, select

from lodestar.adapters.db import drafts_repo
from lodestar.adapters.db.drafts_repo import DraftRepository
from lodestar.adapters.db.engine import connect
from lodestar.adapters.db.examples_index import ExampleIndex
from lodestar.adapters.db.tables import Transaction
from lodestar.adapters.db.transactions_repo import new_row
from lodestar.adapters.embeddings import HashingEmbedder
from lodestar.ai.conversation import Conversations
from lodestar.config.catalog import catalog_of
from lodestar.domain.errors import Conflict
from lodestar.domain.ledger import LineInput


def line(note: str = "pizza", amount: str = "20.00") -> LineInput:
    return LineInput(
        date=date(2026, 3, 1),
        amount=Decimal(amount),
        from_account="Banca Aurora",
        to_account=None,
        category="🍝 Ristoranti",
        subcategory="Pizzeria",
        note=note,
        tag=None,
        exclude_from_stats=False,
    )


def db_file(app: FastAPI) -> Path:
    return Path(app.state.engine.url.database)


@pytest.fixture
def side_by_side(monkeypatch: pytest.MonkeyPatch) -> None:
    """Both callers pass the "still pending?" check before either writes: the worst timing."""
    barrier = threading.Barrier(2)
    check = drafts_repo.ensure_pending

    def both_checked(status: str) -> None:
        check(status)
        with contextlib.suppress(threading.BrokenBarrierError):
            barrier.wait(timeout=2)

    monkeypatch.setattr(drafts_repo, "ensure_pending", both_checked)


def at_once(*calls: Callable[[], Any]) -> list[Any]:
    """Run the calls in parallel threads; each result, or the exception it raised."""
    results: list[Any] = [None] * len(calls)

    def run(i: int) -> None:
        try:
            results[i] = calls[i]()
        except Exception as error:  # noqa: BLE001 - the test inspects it
            results[i] = error

    threads = [threading.Thread(target=run, args=(i,)) for i in range(len(calls))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    return results


def ledger(app: FastAPI) -> list[Transaction]:
    with Session(app.state.engine) as session:
        return list(session.exec(select(Transaction)).all())


@pytest.mark.usefixtures("side_by_side")
def test_two_approvals_at_once_write_the_ledger_once(app: FastAPI) -> None:
    repo = DraftRepository(app.state.engine)
    draft_id = repo.create([line()], "telegram", "pizza 20").draft.id
    assert draft_id is not None
    catalog = catalog_of(app.state.config)
    results = at_once(
        lambda: repo.approve(draft_id, catalog), lambda: repo.approve(draft_id, catalog)
    )
    assert len(ledger(app)) == 1
    assert sum(isinstance(r, Conflict) for r in results) == 1


@pytest.mark.usefixtures("side_by_side")
def test_approve_and_reject_at_once_one_wins(app: FastAPI) -> None:
    repo = DraftRepository(app.state.engine)
    draft_id = repo.create([line()], "telegram", "pizza 20").draft.id
    assert draft_id is not None
    results = at_once(
        lambda: repo.approve(draft_id, catalog_of(app.state.config)), lambda: repo.reject(draft_id)
    )
    assert sum(isinstance(r, Conflict) for r in results) == 1
    status = repo.get(draft_id).draft.status
    assert len(ledger(app)) == (1 if status == "approved" else 0)


@pytest.mark.usefixtures("side_by_side")
def test_a_correction_never_slips_in_while_an_approval_writes(app: FastAPI) -> None:
    repo = DraftRepository(app.state.engine)
    draft_id = repo.create([line()], "telegram", "pizza 20").draft.id
    assert draft_id is not None
    results = at_once(
        lambda: repo.approve(draft_id, catalog_of(app.state.config)),
        lambda: repo.add_version(draft_id, [line(amount="25.00")], "user"),
    )
    # Either the correction lands first and the approval writes the corrected lines, or the
    # approval wins and the correction is refused: never the old lines with a newer version.
    stored = repo.get(draft_id)
    assert stored.draft.status == "approved"
    assert [t.amount_cents for t in ledger(app)] == [int(stored.lines[0].amount * 100)]
    corrected = not isinstance(results[1], Conflict)
    assert stored.draft.version == (2 if corrected else 1)


def busy_timeout(conn: Any) -> int:
    return int(conn.execute("PRAGMA busy_timeout").fetchone()[0])


def test_every_connection_waits_30_seconds_for_a_busy_database(app: FastAPI) -> None:
    with app.state.engine.connect() as conn:
        assert busy_timeout(conn.connection.dbapi_connection) == 30000
    raw = connect(db_file(app))
    try:
        assert busy_timeout(raw) == 30000
    finally:
        raw.close()
    assert busy_timeout(Conversations(db_file(app))._conn) == 30000


def test_a_write_waits_for_another_writer_instead_of_failing(app: FastAPI) -> None:
    held = threading.Event()

    def hold() -> None:
        other = sqlite3.connect(db_file(app), isolation_level=None)
        other.execute("BEGIN IMMEDIATE")
        held.set()
        time.sleep(5.5)  # longer than sqlite3's own default wait
        other.execute("COMMIT")
        other.close()

    t = threading.Thread(target=hold)
    t.start()
    held.wait()
    draft = DraftRepository(app.state.engine).create([line()], "telegram", None)
    t.join()
    assert draft.draft.id is not None


class WritesWhileEmbedding(HashingEmbedder):
    """Another writer that won't wait at all tries to write while we "call Ollama"."""

    def __init__(self, db: Path) -> None:
        super().__init__()
        self.db = db
        self.blocked: list[str] = []

    def embed(self, texts: Any) -> list[list[float]]:
        other = sqlite3.connect(self.db, timeout=0, isolation_level=None)
        try:
            other.execute("BEGIN IMMEDIATE")
            other.execute("ROLLBACK")
        except sqlite3.OperationalError as error:
            self.blocked.append(str(error))
        finally:
            other.close()
        return super().embed(texts)


def test_examples_sync_never_holds_the_database_while_embedding(app: FastAPI) -> None:
    with Session(app.state.engine) as session:
        session.add_all(
            [new_row(line("pizza margherita"), "manual"), new_row(line("sushi"), "manual")]
        )
        session.commit()
    embedder = WritesWhileEmbedding(db_file(app))
    index = ExampleIndex(db_file(app), embedder, "fake-embed")
    index.sync()  # embeds the notes
    with Session(app.state.engine) as session:  # a stale vector: the cleanup DELETE runs first
        session.add(new_row(line("cinema"), "manual"))
        session.commit()
    ExampleIndex(db_file(app), embedder, "another-model").sync()
    assert embedder.blocked == []
