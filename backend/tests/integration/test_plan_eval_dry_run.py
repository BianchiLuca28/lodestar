"""CI dry run of the plan-agent eval (#171): a scripted model plays every case perfectly through
POST /api/plan/ask on the fake persona. Besides the runner, this proves the dataset: every
expected figure comes out of a real tool, every expected citation is returned by one."""

import json
from datetime import date
from pathlib import Path

from lodestar.ai.evals.plan import DEFAULT_DATASET, load_plan_cases, run_scripted


def test_the_scripted_run_scores_every_case_perfectly(tmp_path: Path) -> None:
    cases = load_plan_cases(DEFAULT_DATASET)
    assert len(cases) >= 30 and sum(c.kind == "timing" for c in cases) >= 10

    path, table = run_scripted(cases, tmp_path, date(2026, 12, 8))

    saved = json.loads(path.read_text(encoding="utf-8"))
    assert path.name == "2026-12-08_fake_plan-agent-v1.json"
    metrics = saved["metrics"]
    for key in ("tool_recall", "facts_recall", "answered", "faithful_first_try",
                "passive_first_try", "cite_recall", "timing_passive_first_try",
                "timing_facts_recall"):  # fmt: skip
        failed = [r["id"] for r in saved["results"] if not r[key.removeprefix("timing_")]]
        assert metrics[key] == 1.0, (key, failed)
    assert len(saved["results"]) == len(cases) and "| tool_recall |" in table
