"""The digest eval (#264) runs end to end with a scripted model, as CI does."""

import json
from datetime import date
from pathlib import Path

from lodestar.ai.evals.digest import (
    DEFAULT_DATASET,
    dates_right,
    load_cases,
    run_scripted,
    sentences,
)


def test_the_dry_run_scores_every_case_perfectly(tmp_path: Path) -> None:
    cases = load_cases(DEFAULT_DATASET)
    assert len(cases) >= 6
    path, table = run_scripted(cases, tmp_path, date(2026, 12, 26))
    result = json.loads(path.read_text(encoding="utf-8"))
    failing = {k: v for k, v in result["metrics"].items() if k != "seconds_per_case" and v != 1.0}
    assert failing == {}, result["results"]
    assert any(r["overdue"] for r in result["results"])  # the set has overdue deadlines
    assert "| dates_right | 1.000 |" in table


def test_an_overdue_date_must_be_written_as_past() -> None:
    due = [date(2026, 11, 3)]
    assert not dates_right("Fai il bonifico entro il 03/11.", due)
    assert not dates_right("Fai il bonifico entro il 3 novembre.", due)
    assert dates_right("Il bonifico era dovuto il 03/11 e non risulta ancora.", due)
    assert dates_right("Il bonifico andava fatto entro il 3/11.", due)
    assert dates_right("Fai il PAC entro il 15/12.", due)  # another date


def test_sentences_are_counted() -> None:
    assert sentences("Uno. Due!\n- Tre") == 3
