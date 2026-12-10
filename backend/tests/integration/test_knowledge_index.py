"""The knowledge index: files in knowledge/ read, chunked, embedded and kept in step (#185)."""

from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from lodestar.adapters.db.engine import db_path, migrate
from lodestar.adapters.db.knowledge_index import KnowledgeIndex
from lodestar.adapters.embeddings import HashingEmbedder
from lodestar.adapters.knowledge_files import read_chunks

MakePdf = Callable[[list[list[str]]], bytes]

CHAPTER = [
    "1. Il fondo emergenza",
    "Il fondo emergenza copre sei mesi di spese essenziali.",
    "Si tiene su un conto deposito, sempre disponibile.",
]


class CountingEmbedder(HashingEmbedder):
    def __init__(self) -> None:
        super().__init__()
        self.texts: list[str] = []

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        self.texts += texts
        return super().embed(texts)


class EmbedderDown:
    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        raise ConnectionError("Ollama is not running")


@pytest.fixture
def db(tmp_path: Path) -> Path:
    path = db_path(tmp_path / "data")
    migrate(path)
    return path


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    path = tmp_path / "knowledge"
    path.mkdir()
    (path / "README.md").write_text("# Knowledge\n\nPut your course material here.\n")
    return path


def test_pdf_and_markdown_files_in_subfolders_are_indexed_readme_and_others_ignored(
    db: Path, folder: Path, text_pdf: MakePdf
) -> None:
    (folder / "corso").mkdir()
    (folder / "corso" / "lezione1.pdf").write_bytes(text_pdf([CHAPTER, ["2. Le cedole"]]))
    (folder / "note.md").write_text("# ETF\n\nUn ETF replica un indice a costi bassi.\n")
    (folder / "foto.jpg").write_bytes(b"\xff\xd8 not indexed")

    report = KnowledgeIndex(db, HashingEmbedder(), "bge-m3").sync(folder)

    assert sorted(report.indexed) == ["corso/lezione1.pdf", "note.md"]
    files = {f.path: f for f in KnowledgeIndex(db, HashingEmbedder(), "bge-m3").files(folder)}
    assert set(files) == {"corso/lezione1.pdf", "note.md"}
    pdf = files["corso/lezione1.pdf"]
    assert (pdf.pages, pdf.chunks, pdf.error, pdf.pending) == (2, 1, None, False)
    assert pdf.indexed_at is not None
    assert (files["note.md"].pages, files["note.md"].chunks) == (None, 1)


def test_unchanged_files_are_not_embedded_again_changed_and_removed_ones_follow(
    db: Path, folder: Path, text_pdf: MakePdf
) -> None:
    embedder = CountingEmbedder()
    index = KnowledgeIndex(db, embedder, "bge-m3")
    (folder / "a.md").write_text("# A\n\nPrimo testo.\n")
    (folder / "b.md").write_text("# B\n\nSecondo testo.\n")
    index.sync(folder)
    embedder.texts.clear()

    assert index.sync(folder).indexed == []
    assert embedder.texts == []

    (folder / "a.md").write_text("# A\n\nTesto cambiato.\n")
    (folder / "b.md").unlink()
    report = index.sync(folder)

    assert (report.indexed, report.removed) == (["a.md"], ["b.md"])
    assert embedder.texts == ["A\n\nTesto cambiato."]  # the section's title goes first
    assert [f.path for f in index.files(folder)] == ["a.md"]
    assert index.chunk_texts() == ["Testo cambiato."]  # the old chunks are gone


def test_a_new_embedding_model_reindexes_everything(db: Path, folder: Path) -> None:
    (folder / "a.md").write_text("Testo.\n")
    KnowledgeIndex(db, HashingEmbedder(), "bge-m3").sync(folder)
    assert KnowledgeIndex(db, HashingEmbedder(), "other-embed").sync(folder).indexed == ["a.md"]


def test_new_chunking_rules_reindex_everything(
    db: Path, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (folder / "a.md").write_text("Testo.\n")
    KnowledgeIndex(db, HashingEmbedder(), "bge-m3").sync(folder)
    monkeypatch.setattr("lodestar.adapters.db.knowledge_index.CHUNKING_VERSION", "test-next")
    assert KnowledgeIndex(db, HashingEmbedder(), "bge-m3").sync(folder).indexed == ["a.md"]


def test_an_unreadable_file_is_listed_with_its_error_and_never_blocks_the_others(
    db: Path, folder: Path
) -> None:
    (folder / "rotto.pdf").write_bytes(b"%PDF-1.4 truncated")
    (folder / "buono.md").write_text("Testo buono.\n")
    index = KnowledgeIndex(db, HashingEmbedder(), "bge-m3")

    report = index.sync(folder)

    assert (report.indexed, report.failed) == (["buono.md"], ["rotto.pdf"])
    files = {f.path: f for f in index.files(folder)}
    assert files["rotto.pdf"].error == "unreadable" and files["rotto.pdf"].chunks == 0


def test_with_the_model_down_nothing_is_marked_indexed_and_the_next_run_catches_up(
    db: Path, folder: Path
) -> None:
    (folder / "a.md").write_text("Testo.\n")
    with pytest.raises(ConnectionError):
        KnowledgeIndex(db, EmbedderDown(), "bge-m3").sync(folder)

    [pending] = KnowledgeIndex(db, HashingEmbedder(), "bge-m3").files(folder)
    assert pending.pending and pending.indexed_at is None
    assert KnowledgeIndex(db, HashingEmbedder(), "bge-m3").sync(folder).indexed == ["a.md"]


def test_scanned_pages_are_read_by_the_ocr_model(tmp_path: Path, text_pdf: MakePdf) -> None:
    path = tmp_path / "scansione.pdf"
    path.write_bytes(text_pdf([CHAPTER, []]))  # page 2 has no text layer: a scan
    seen: list[bytes] = []

    def ocr(image: bytes) -> str:
        seen.append(image)
        return "2. Le obbligazioni\nUn BTP paga una cedola ogni sei mesi."

    reading = read_chunks(path, ocr)

    assert len(seen) == 1 and seen[0][:2] == b"\xff\xd8"  # one page, sent as a JPEG
    assert (reading.pages, reading.unread_pages) == (2, 0)
    assert [(c.section, c.page_from) for c in reading.chunks] == [
        ("1. Il fondo emergenza", 1),
        ("2. Le obbligazioni", 2),
    ]


def test_without_an_ocr_model_scanned_pages_are_counted_and_retried_once_one_exists(
    db: Path, folder: Path, text_pdf: MakePdf
) -> None:
    (folder / "misto.pdf").write_bytes(text_pdf([CHAPTER, []]))
    (folder / "scansione.pdf").write_bytes(text_pdf([[], []]))
    index = KnowledgeIndex(db, HashingEmbedder(), "bge-m3")

    report = index.sync(folder)
    assert (report.indexed, report.failed) == (["misto.pdf"], ["scansione.pdf"])
    files = {f.path: f for f in index.files(folder)}
    assert (files["misto.pdf"].unread_pages, files["misto.pdf"].chunks) == (1, 1)
    assert files["scansione.pdf"].error == "no_text"

    assert index.sync(folder).indexed == []  # no OCR model yet: nothing new to try
    report = index.sync(folder, ocr=lambda image: "Testo letto dalla scansione.")
    assert sorted(report.indexed) == ["misto.pdf", "scansione.pdf"]
    assert all(f.unread_pages == 0 and f.error is None for f in index.files(folder))
