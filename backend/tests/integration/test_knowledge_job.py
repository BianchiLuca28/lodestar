"""The knowledge job: run at startup, hourly and by `make index-knowledge`; never fatal (#185)."""

import logging
import shutil
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, HumanMessage

from lodestar.adapters.db.engine import db_path, migrate
from lodestar.adapters.db.knowledge_index import KnowledgeIndex
from lodestar.adapters.embeddings import HashingEmbedder
from lodestar.jobs.knowledge import main, ocr_with, sync_knowledge

EXAMPLE = Path(__file__).parents[3] / "config.example"


class EmbedderDown:
    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        raise ConnectionError("Ollama is not running")


class Recording(GenericFakeChatModel):
    seen: list[Any] = []

    def invoke(self, input: Any, *args: Any, **kwargs: Any) -> Any:  # noqa: A002
        self.seen.append(input)
        return super().invoke(input, *args, **kwargs)


def test_the_model_down_is_logged_never_raised_and_nothing_is_indexed(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    db = db_path(tmp_path / "data")
    migrate(db)
    folder = tmp_path / "knowledge"
    folder.mkdir()
    (folder / "a.md").write_text("Testo.\n")

    with caplog.at_level(logging.WARNING):
        assert sync_knowledge(KnowledgeIndex(db, EmbedderDown(), "bge-m3"), folder, None) is None

    assert "knowledge" in caplog.text.lower()
    [file] = KnowledgeIndex(db, HashingEmbedder(), "bge-m3").files(folder)
    assert file.pending


def test_a_scanned_page_is_sent_to_the_ocr_model_as_an_image() -> None:
    vision = Recording(messages=iter([AIMessage(content="  Testo letto.  ")]))

    assert ocr_with(vision)(b"\xff\xd8jpeg") == "Testo letto."
    [[message]] = vision.seen
    assert isinstance(message, HumanMessage)
    image = next(p for p in message.content if isinstance(p, dict) and p["type"] == "image_url")
    assert image["image_url"]["url"].startswith("data:image/jpeg;base64,")


def test_make_index_knowledge_indexes_the_folder_and_prints_what_it_did(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = tmp_path / "config"
    shutil.copytree(EXAMPLE, config)
    folder = tmp_path / "knowledge"
    folder.mkdir()
    (folder / "note.md").write_text("# ETF\n\nUn ETF replica un indice.\n")
    manual = tmp_path / "manual"
    manual.mkdir()
    (manual / "inbox.md").write_text("# Inbox\n\nLe bozze aspettano la tua approvazione.\n")
    args = ["--config", str(config), "--data", str(tmp_path / "data"), "--knowledge", str(folder),
            "--manual", str(manual)]  # fmt: skip

    assert main(args, embedder=HashingEmbedder()) == 0
    out = capsys.readouterr().out
    assert "1 indexed" in out and "Manual: 1 pages indexed" in out  # the manual too (#194)
    assert main(args, embedder=HashingEmbedder()) == 0
    out = capsys.readouterr().out
    assert "up to date" in out.lower() and "Manual" not in out
