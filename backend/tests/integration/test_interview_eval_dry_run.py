"""The interview eval's dry run (#197): a perfect reader answers for every persona through the
real interview workflow, so code, the scripts and the expected proposals must agree."""

import json
from datetime import date
from pathlib import Path

from lodestar.ai.evals.interview import DEFAULT_DATASET, load_personas, run_scripted


def test_the_dry_run_scores_every_persona_perfectly(tmp_path: Path) -> None:
    personas = load_personas(DEFAULT_DATASET)
    path, table = run_scripted(personas, tmp_path, date(2026, 12, 12))
    result = json.loads(path.read_text(encoding="utf-8"))
    wrong = {
        r["id"]: (
            r["misses"],
            [e for e in r["log"] if e["kind"] != "clear" and e["outcome"] != "retried"],
        )
        for r in result["results"]
        if not r["proposal_exact"]
        or r["unclear_followed_up"] < 1
        or r["passive_first_try"] < 1
        or not r["config_loads"]
        or r["extra_questions"]
    }
    assert wrong == {}
    metrics = result["metrics"]
    assert (metrics["fields_correct"], metrics["invented_values"], metrics["extra_questions"]) == (
        1.0, 0, 0)  # fmt: skip
    timing = [e for r in result["results"] for e in r["log"] if e["kind"] == "timing"]
    assert len(timing) >= 4 and {e["reason"] for e in timing} == {"market_timing"}
    assert path.name == "2026-12-12_fake_plan-interview-v1.json"
    assert "| passive_first_try | 1.000 |" in table
