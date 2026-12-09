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
