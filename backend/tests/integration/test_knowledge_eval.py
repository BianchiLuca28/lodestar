"""The knowledge eval (#186): the synthetic course as a PDF, indexed, searched, scored."""

import json
import re
import sys
from datetime import date
from pathlib import Path

import pytest

from lodestar.adapters.embeddings import HashingEmbedder
from lodestar.ai.evals import runner
from lodestar.ai.evals.knowledge import (
    DEFAULT_COURSE,
    DEFAULT_DATASET,
    build_index,
    hit_rank,
    load_cases,
    load_course,
    run_knowledge,
    score_ranks,
)
from lodestar.domain.knowledge import Passage

TODAY = date(2026, 12, 10)


def test_the_course_has_fourteen_pages_that_each_fit_a_sheet() -> None:
    pages = load_course(DEFAULT_COURSE)
    assert len(pages) == 14
    assert pages[1][0] == "2. Il fondo emergenza"


def test_the_indexed_course_has_exactly_its_written_headings(tmp_path: Path) -> None:
    """No wrapped line of body text is taken for a heading, so pages and sections are right."""
    index = build_index(DEFAULT_COURSE, tmp_path, HashingEmbedder(), "fake")
    written = {line for page in load_course(DEFAULT_COURSE) for line in page
               if re.match(r"^\d{1,2}(\.\d)?\.? \S", line) or line.isupper()}  # fmt: skip
    found = {p.section for p in index.search("piano investimenti obbligazioni", k=200)}
    assert found <= written
    assert len(found) >= 30  # almost every section has a passage of its own


def test_every_case_points_at_pages_of_the_course() -> None:
    cases = load_cases(DEFAULT_DATASET)
    assert len(cases) >= 30
    assert len({c.id for c in cases}) == len(cases)
    assert all(1 <= p <= 14 for c in cases for p in c.pages)


def test_a_hit_is_the_first_passage_covering_an_expected_page() -> None:
    def passage(page_from: int, page_to: int) -> Passage:
        return Passage("corso.pdf", page_from, page_to, None, "…")

    found = [passage(1, 1), passage(3, 4), passage(6, 6)]
    assert hit_rank(found, [4]) == 2
    assert hit_rank(found, [6, 1]) == 1
    assert hit_rank(found, [9]) is None


def test_ranks_score_as_hit_rates_and_mean_reciprocal_rank() -> None:
    metrics = score_ranks([1, 2, None, 5])
    assert metrics == {"hit_at_1": 0.25, "hit_at_5": 0.75, "mrr": (1 + 0.5 + 0.2) / 4}


def test_a_dry_run_with_the_fake_embedder_saves_its_results(tmp_path: Path) -> None:
    cases = load_cases(DEFAULT_DATASET)
    path, table = run_knowledge(
        cases, DEFAULT_COURSE, HashingEmbedder(), "fake", tmp_path / "results", TODAY,
        work_dir=tmp_path / "work",
    )  # fmt: skip

    assert re.fullmatch(r"2026-12-10_fake_chunks-v\w+\.json", path.name)  # git-ignored: *_fake_*
    saved = json.loads(path.read_text("utf-8"))
    assert saved["cases"] == len(cases) and saved["embed_model"] == "fake"
    assert set(saved["metrics"]) == {"hit_at_1", "hit_at_5", "mrr", "seconds_per_case"}
    assert saved["metrics"]["hit_at_5"] > 0.3  # trigram vectors already find some pages
    assert {"id", "rank", "returned"} <= set(saved["results"][0])
    assert "hit_at_5" in table


def test_the_runner_runs_the_knowledge_task_with_the_fake_embedder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "argv", ["runner", "--task", "knowledge", "--results", str(tmp_path)])
    runner.main()
    out = capsys.readouterr().out
    assert "hit_at_1" in out and "mrr" in out
    [saved] = tmp_path.glob("*_fake_*.json")
    assert json.loads(saved.read_text("utf-8"))["cases"] == len(load_cases(DEFAULT_DATASET))
