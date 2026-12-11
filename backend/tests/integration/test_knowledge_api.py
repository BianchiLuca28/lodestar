"""GET /api/knowledge: what the knowledge index holds, as the Chat page lists it (#185)."""

from collections.abc import Callable
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from lodestar.config.settings import Settings

CHAPTER = ["1. Il fondo emergenza", "Il fondo emergenza copre sei mesi di spese essenziali."]


def test_an_empty_or_missing_folder_lists_nothing(app: FastAPI) -> None:
    body = TestClient(app).get("/api/knowledge").json()
    assert body == {"folder_found": False, "ocr_available": True, "files": []}  # models.vision set


def test_files_are_listed_with_pages_chunks_errors_and_what_waits(
    app: FastAPI, settings: Settings, text_pdf: Callable[[list[list[str]]], bytes]
) -> None:
    folder: Path = settings.knowledge_dir
    folder.mkdir()
    (folder / "corso").mkdir()
    (folder / "corso" / "lezione.pdf").write_bytes(text_pdf([CHAPTER, []]))
    (folder / "rotto.pdf").write_bytes(b"%PDF-1.4 truncated")
    app.state.knowledge.sync(folder)
    (folder / "nuovo.md").write_text("# Nota\n\nAncora da leggere.\n")

    body = TestClient(app).get("/api/knowledge").json()

    assert body["folder_found"] is True
    files = {f["path"]: f for f in body["files"]}
    assert list(files) == ["corso/lezione.pdf", "nuovo.md", "rotto.pdf"]
    lesson = files["corso/lezione.pdf"]
    assert (lesson["pages"], lesson["unread_pages"], lesson["chunks"]) == (2, 1, 1)
    assert lesson["error"] is None and lesson["pending"] is False and lesson["indexed_at"]
    assert files["nuovo.md"]["pending"] is True and files["nuovo.md"]["indexed_at"] is None
    assert files["rotto.pdf"]["error"] == "unreadable"


def test_a_course_file_is_served_for_a_citation_and_nothing_else_is(
    app: FastAPI, settings: Settings, text_pdf: Callable[[list[list[str]]], bytes]
) -> None:
    folder: Path = settings.knowledge_dir
    (folder / "corso").mkdir(parents=True)
    (folder / "corso" / "lezione.pdf").write_bytes(text_pdf([CHAPTER]))
    (folder / "nota.md").write_text("# Nota\n\nTesto.\n", encoding="utf-8")
    (folder / "segreto.txt").write_text("no")
    (settings.data_dir / "fuori.md").write_text("# Fuori\n")
    client = TestClient(app)

    pdf = client.get("/api/knowledge/file", params={"path": "corso/lezione.pdf"})
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    assert pdf.headers["content-disposition"].startswith("inline")
    note = client.get("/api/knowledge/file", params={"path": "nota.md"})
    assert note.headers["content-type"].startswith("text/plain") and "Testo." in note.text

    for path in ["segreto.txt", "../fuori.md", "README.md", "manca.pdf", "corso/../nota.md"]:
        assert client.get("/api/knowledge/file", params={"path": path}).status_code == 404


def test_a_manual_page_is_served_for_a_citation_and_nothing_else_is(app: FastAPI) -> None:
    """#194: the pages of the shipped manual only, by the name the index knows them by."""
    client = TestClient(app)
    page = client.get("/api/manual/file", params={"path": "pages/inbox.md"})
    assert page.status_code == 200
    assert page.headers["content-type"].startswith("text/plain")
    assert page.text.startswith("# Inbox")
    for path in ("../../CONTEXT.md", "README.md", "pages/missing.md", "../config/rules.yaml"):
        assert client.get("/api/manual/file", params={"path": path}).status_code == 404
