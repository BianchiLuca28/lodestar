"""The knowledge eval: does search_knowledge find the page that answers a question? (#186, §6.5)

Usage: make eval ARGS="--task knowledge [--live [--model NAME]] [--compare]"

The synthetic course (`evals/datasets/knowledge/course.md`, written for Lodestar) is turned into
a real PDF, indexed exactly as the user's knowledge/ is (text layer, headings, pages), and each
question is searched. A hit is a returned passage covering one of the case's expected pages:
`hit_at_1`, `hit_at_5` and the mean reciprocal rank `mrr` (0 when no passage of the 5 covers it).
Without --live the hashing embedder runs (CI); with --live the configured `models.embed`.
"""

import json
import re
import time
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from lodestar.adapters.db.engine import db_path, migrate
from lodestar.adapters.db.knowledge_index import KnowledgeIndex
from lodestar.adapters.embeddings import Embedder
from lodestar.ai.evals.runner import REPO_ROOT, _previous, _slug, _table
from lodestar.ai.evals.text_pdf import text_pdf
from lodestar.domain.knowledge import CHUNKING_VERSION, Passage

DATASET_DIR = REPO_ROOT / "evals" / "datasets" / "knowledge"
DEFAULT_COURSE = DATASET_DIR / "course.md"
DEFAULT_DATASET = DATASET_DIR / "cases.jsonl"
DEFAULT_RESULTS = REPO_ROOT / "evals" / "results" / "knowledge"
PDF_NAME = "corso-finanza-personale.pdf"
K = 5
_COMMENT = re.compile(r"<!--(?!\s*pagina\s*-->).*?-->", re.S)
_PAGE = re.compile(r"<!--\s*pagina\s*-->")


class KnowledgeCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    question: str
    pages: list[int]  # any of them answers it


def load_course(path: Path) -> list[list[str]]:
    """The course's pages, each a list of lines (headings and paragraphs)."""
    text = _COMMENT.sub("", path.read_text(encoding="utf-8"))
    pages = _PAGE.split(text)[1:]
    return [[line.strip() for line in page.splitlines() if line.strip()] for page in pages]


def load_cases(path: Path) -> list[KnowledgeCase]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [KnowledgeCase.model_validate_json(line) for line in lines if line.strip()]


def build_index(course: Path, work_dir: Path, embedder: Embedder, model: str) -> KnowledgeIndex:
    """The course written as a PDF into a fresh knowledge folder, indexed in a fresh database."""
    folder = work_dir / "knowledge"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / PDF_NAME).write_bytes(text_pdf(load_course(course)))
    db = db_path(work_dir / "data")
    migrate(db)
    index = KnowledgeIndex(db, embedder, model)
    index.sync(folder)
    return index


def hit_rank(found: Sequence[Passage], pages: Sequence[int]) -> int | None:
    """The 1-based rank of the first passage covering an expected page; None: no hit."""
    for rank, passage in enumerate(found, start=1):
        start, end = passage.page_from, passage.page_to or passage.page_from
        if start is not None and end is not None and any(start <= p <= end for p in pages):
            return rank
    return None


def score_ranks(ranks: Sequence[int | None]) -> dict[str, float]:
    n = len(ranks) or 1
    return {
        "hit_at_1": sum(r == 1 for r in ranks) / n,
        "hit_at_5": sum(r is not None and r <= K for r in ranks) / n,
        "mrr": sum(1 / r for r in ranks if r is not None) / n,
    }


def _pages(p: Passage) -> str:
    return f"{p.page_from}" if p.page_to in (None, p.page_from) else f"{p.page_from}-{p.page_to}"


def run_knowledge(
    cases: Sequence[KnowledgeCase],
    course: Path,
    embedder: Embedder,
    model: str,
    results_dir: Path,
    today: date,
    compare: bool = False,
    work_dir: Path | None = None,
) -> tuple[Path, str]:
    import tempfile

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        index = build_index(course, work_dir or Path(temp), embedder, model)
        started = time.perf_counter()
        results = []
        ranks: list[int | None] = []
        for case in cases:
            found = index.search(case.question, K)
            rank = hit_rank(found, case.pages)
            ranks.append(rank)
            results.append({"id": case.id, "pages": case.pages, "rank": rank,
                            "returned": [_pages(p) for p in found]})  # fmt: skip
        elapsed = time.perf_counter() - started
    metrics = score_ranks(ranks)
    metrics["seconds_per_case"] = elapsed / len(cases) if cases else 0.0
    results_dir.mkdir(parents=True, exist_ok=True)
    path = results_dir / f"{today.isoformat()}_{_slug(model)}_chunks-v{CHUNKING_VERSION}.json"
    before = _previous(results_dir, exclude=path) if compare else None
    payload = {
        "date": today.isoformat(),
        "embed_model": model,
        "chunking_version": CHUNKING_VERSION,
        "cases": len(cases),
        "metrics": metrics,
        "results": results,
    }
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path, _table(metrics, before)
