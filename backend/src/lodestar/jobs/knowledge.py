"""Knowledge index job (#185): knowledge/ indexed at startup, hourly, and by a make target.

A file is read again only when it changed (see KnowledgeIndex.sync), so the hourly run costs a
hash per file. A model that is down is logged, never raised: the app runs without the index and
the next run catches up. Scanned pages go to the OCR model (`models.vision`), page by page: a
long scan takes a while the first time, in the background.
"""

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from langchain_core.language_models import BaseChatModel

from lodestar.adapters.db.engine import db_path, migrate
from lodestar.adapters.db.knowledge_index import KnowledgeIndex, SyncReport
from lodestar.adapters.embeddings import Embedder, OpenAICompatEmbedder
from lodestar.adapters.knowledge_files import Ocr
from lodestar.adapters.llm import model_for
from lodestar.ai.graphs.read_receipt import ocr_message
from lodestar.config.loader import ConfigError, load_config
from lodestar.config.settings import DEFAULT_MANUAL_DIR, Settings
from lodestar.domain.receipts import ReceiptImage

log = logging.getLogger(__name__)
OCR_TIMEOUT_S = 300  # a page on a CPU is slow
KNOWLEDGE_DELAY_MIN = 1  # after startup: the startup jobs call the model first


def ocr_with(vision: BaseChatModel) -> Ocr:
    """A scanned page (a JPEG) read by the OCR model, as receipts are."""

    def read(image: bytes) -> str:
        message = ocr_message(ReceiptImage(image, "image/jpeg"))
        return str(vision.invoke([message]).content).strip()

    return read


def sync_knowledge(index: KnowledgeIndex, folder: Path, ocr: Ocr | None) -> SyncReport | None:
    """The index brought in step with the folder; None when a model call failed (logged)."""
    try:
        report = index.sync(folder, ocr)
    except Exception:  # Ollama down, a timeout: the next run takes it up again
        log.warning("Knowledge index not updated: the model could not be reached", exc_info=True)
        return None
    if report.folder_missing:  # an unmounted volume must not empty the index (#260)
        log.warning(
            "Knowledge index (%s): %s is missing or has no files; the index is kept as it was",
            index.source,
            folder,
        )
    if report.indexed or report.failed or report.removed:
        log.info(
            "Knowledge index: %d indexed, %d failed or without text, %d removed",
            len(report.indexed),
            len(report.failed),
            len(report.removed),
        )
    return report


def main(argv: Sequence[str] | None = None, embedder: Embedder | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Index the files of knowledge/ and the manual now."
    )
    parser.add_argument("--config", type=Path, default=Path("config"))
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--knowledge", type=Path, default=Path("knowledge"))
    parser.add_argument("--manual", type=Path, default=DEFAULT_MANUAL_DIR)
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(exc, file=sys.stderr)
        return 1
    settings = Settings.from_config(config)
    models = config.settings.models
    embed_at = settings.endpoint(models.embed)
    db = db_path(args.data)
    migrate(db)
    embed = embedder or OpenAICompatEmbedder(embed_at.base_url, embed_at.name)
    manual = sync_knowledge(
        KnowledgeIndex(db, embed, embed_at.name, source="manual"), args.manual, None
    )
    if manual is None:
        print("The model could not be reached: is Ollama running?", file=sys.stderr)
        return 1
    if manual.indexed or manual.removed:
        print(f"Manual: {len(manual.indexed)} pages indexed, {len(manual.removed)} removed.")
    index = KnowledgeIndex(db, embed, embed_at.name)
    vision = settings.endpoint(models.vision) if models.vision else None
    ocr = ocr_with(model_for(vision, OCR_TIMEOUT_S)) if vision else None
    report = sync_knowledge(index, args.knowledge, ocr)
    if report is None:
        print("The model could not be reached: is Ollama running?", file=sys.stderr)
        return 1
    if not (report.indexed or report.failed or report.removed):
        print("The knowledge index is up to date.")
        return 0
    print(
        f"{len(report.indexed)} indexed, {len(report.failed)} without text,"
        f" {len(report.removed)} removed."
    )
    for path in report.failed:
        print(f"  no text: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
