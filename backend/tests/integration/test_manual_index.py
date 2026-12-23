"""The manual is indexed as its own source, next to the user's knowledge/ (#194)."""

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from lodestar.adapters.db.engine import db_path, migrate
from lodestar.adapters.db.knowledge_index import KnowledgeIndex
from lodestar.adapters.embeddings import HashingEmbedder

MANUAL = Path(__file__).resolve().parents[3] / "docs" / "manual"


@pytest.fixture
def db(tmp_path: Path) -> Path:
    path = db_path(tmp_path)
    migrate(path)
    return path


def write(folder: Path, name: str, text: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(text, encoding="utf-8")


def test_the_two_sources_live_side_by_side_even_with_the_same_file_name(
    db: Path, tmp_path: Path
) -> None:
    course, manual = tmp_path / "knowledge", tmp_path / "manual"
    write(course, "inbox.md", "# Fondo\n\nIl fondo emergenza copre sei mesi di spese.")
    write(manual, "inbox.md", "# Inbox\n\n## Approva tutte\n\nApprova le bozze complete.")
    embedder = HashingEmbedder()
    knowledge = KnowledgeIndex(db, embedder, "bge-m3")
    manual_index = KnowledgeIndex(db, embedder, "bge-m3", source="manual")
    assert knowledge.sync(course).indexed == ["inbox.md"]
    assert manual_index.sync(manual).indexed == ["inbox.md"]

    [course_hit] = knowledge.search("approva tutte le bozze", k=5)
    assert "fondo emergenza" in course_hit.text  # only its own source, however close the other
    [manual_hit] = manual_index.search("fondo emergenza", k=5)
    assert manual_hit.section == "Inbox › Approva tutte"
    assert [f.path for f in knowledge.files(course)] == ["inbox.md"]

    # a sync of one source never removes the other's files (another page keeps the folder
    # from looking unmounted, #260)
    write(manual, "piano.md", "# Piano\n\n## Regole\n\nLe regole del piano.")
    (manual / "inbox.md").unlink()
    assert manual_index.sync(manual).removed == ["inbox.md"]
    assert knowledge.search("fondo", k=5) != []
    assert [p.file for p in manual_index.search("fondo", k=5)] == ["piano.md"]


def test_a_changed_manual_page_is_read_again_and_an_unchanged_one_is_not(
    db: Path, tmp_path: Path
) -> None:
    manual = tmp_path / "manual"
    write(manual, "chat.md", "# Chat\n\nNessuna ricerca sul web.")
    write(manual, "piano.md", "# Piano\n\nLe regole del piano.")
    index = KnowledgeIndex(db, HashingEmbedder(), "bge-m3", source="manual")
    assert index.sync(manual).indexed == ["chat.md", "piano.md"]
    write(manual, "chat.md", "# Chat\n\nNessuna ricerca sul web, mai.")
    assert index.sync(manual).indexed == ["chat.md"]
    assert index.sync(manual).indexed == []


def test_the_real_manual_is_indexed_page_by_page_with_its_headings(db: Path) -> None:
    index = KnowledgeIndex(db, HashingEmbedder(), "bge-m3", source="manual")
    report = index.sync(MANUAL)
    assert "pages/inbox.md" in report.indexed and "README.md" not in report.indexed
    assert report.failed == []
    sections = {p.section for p in index.search("Approva tutte", k=8)}
    assert any(s and s.startswith("Inbox") for s in sections)


def test_app_startup_indexes_the_manual_at_once_not_after_a_minute(app: FastAPI) -> None:
    """#212: a question about the app asked right after startup finds the manual."""
    import time

    with TestClient(app):
        deadline = time.monotonic() + 10
        while not app.state.manual.search("Approva tutte", 1) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert app.state.manual.search("Approva tutte", 1) != []
        jobs = {job.id: job for job in app.state.scheduler.get_jobs()}
    assert {"manual", "knowledge"} <= set(jobs)
