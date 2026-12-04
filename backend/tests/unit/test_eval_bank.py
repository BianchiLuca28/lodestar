"""The bank-line eval set and its metrics (issue #137, design §6.5)."""

import json
from datetime import date
from pathlib import Path

from lodestar.ai.evals.bank import (
    DEFAULT_DATASET,
    Pick,
    ScriptedBankPredictor,
    load_bank_cases,
    run_bank,
    score_bank,
)
from lodestar.config.catalog import catalog_of
from lodestar.config.loader import load_config

EXAMPLE = Path(__file__).parents[3] / "config.example"


def test_the_fake_set_has_about_thirty_cases_in_the_fake_persona_s_categories() -> None:
    cases = load_bank_cases(DEFAULT_DATASET)
    assert len(cases) >= 30
    assert len({c.id for c in cases}) == len(cases)
    catalog = catalog_of(load_config(EXAMPLE))
    for case in cases:
        allowed = catalog.categories[case.expected.category]  # KeyError: not configured
        assert not allowed or case.expected.subcategory in allowed, case.id
    assert {c.direction for c in cases} == {"in", "out"}
    assert any(c.hint is None for c in cases) is False  # Intesa always gives its category


def test_category_and_subcategory_accuracy() -> None:
    right = Pick(category="🥦 Spesa", subcategory="Supermercato")
    pairs = [
        (right, right),
        (right, Pick(category="🥦 Spesa", subcategory="Mercato")),  # category only
        (right, Pick(category="", subcategory=None)),  # nothing suggested
        (right, Pick(category="🍝 Ristoranti", subcategory="Caffè")),
    ]
    metrics = score_bank(pairs)
    assert metrics["category_accuracy"] == 0.5
    assert metrics["subcategory_accuracy"] == 0.25  # both right
    assert metrics["suggested_rate"] == 0.75


def test_a_run_saves_the_metrics_per_model_and_prompt(tmp_path: Path) -> None:
    cases = load_bank_cases(DEFAULT_DATASET)
    path, table = run_bank(
        cases, ScriptedBankPredictor.from_cases(cases), tmp_path, date(2026, 12, 4)
    )
    saved = json.loads(path.read_text("utf-8"))
    assert path.name == "2026-12-04_fake_v0.json"
    assert saved["cases"] == len(cases)
    assert saved["metrics"]["category_accuracy"] == 1.0
    assert "| category_accuracy | 1.000 |" in table
