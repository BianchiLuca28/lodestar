"""The chat eval's dry run (#191): a scripted model plays every case perfectly, through the real
tools, checks and citation code, on the fake persona and the synthetic course."""

import json
from datetime import date
from pathlib import Path

from lodestar.ai.evals.chat import DEFAULT_DATASET, load_chat_cases, run_scripted


def test_the_dry_run_scores_every_case_perfectly(tmp_path: Path) -> None:
    cases = load_chat_cases(DEFAULT_DATASET)
    assert len(cases) >= 50 and sum(c.kind == "timing" for c in cases) >= 8
    assert sum(c.kind == "manual" for c in cases) >= 20  # questions about the app (#194)
    path, table = run_scripted(cases, tmp_path, date(2026, 12, 10))
    result = json.loads(path.read_text(encoding="utf-8"))
    failing = {k: v for k, v in result["metrics"].items() if k != "seconds_per_case" and v != 1.0}
    assert failing == {}, [
        r for r in result["results"] if r["facts_recall"] < 1 or r["cited"] is False
    ]
    assert path.name == "2026-12-10_fake_chat-v3.json" and "| cite_recall | 1.000 |" in table
