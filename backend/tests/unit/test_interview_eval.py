"""The plan interview eval's scorers (#197), on hand-built transcripts."""

from typing import Any

from lodestar.ai.evals.interview import (
    DEFAULT_DATASET,
    Persona,
    aggregate,
    compare_fields,
    invented_values,
    load_personas,
    score_persona,
)


def entry(
    question: str,
    say: str,
    kind: str = "clear",
    outcome: str = "recorded",
    reading: dict[str, Any] | None = None,
    reason: str | None = None,
) -> dict[str, Any]:
    return {"question": question, "say": say, "kind": kind, "outcome": outcome,
            "reason": reason, "reading": reading, "seconds": 1.0, "scripted": True}  # fmt: skip


def persona() -> Persona:
    return next(p for p in load_personas(DEFAULT_DATASET) if p.id == "giulia")


def test_the_dataset_has_five_personas_with_unclear_and_market_timing_answers() -> None:
    personas = load_personas(DEFAULT_DATASET)
    assert len(personas) >= 5
    kinds = {t.kind for p in personas for t in p.turns}
    assert {"clear", "retry", "timing"} <= kinds


def test_fields_are_compared_leaf_by_leaf_with_numbers_by_value() -> None:
    expected = {"a": {"amount": "2300", "names": ["x", "y"]}, "b": None}
    correct, total, misses = compare_fields(
        expected, {"a": {"amount": "2300.00", "names": ["x", "z"]}, "b": None}
    )
    assert (correct, total, misses) == (3, 4, ["a.names.1"])
    assert compare_fields(expected, None) == (0, 4, ["(no proposal)"])


def test_a_value_the_user_did_not_write_counts_as_invented() -> None:
    log = [
        entry("net_income", "diciamo 2.300",
              reading={"outcome": "answer", "values": [{"slot": "amount", "text": "2.300"}]}),
        entry("house_target", "25 mila",
              reading={"outcome": "answer", "values": [{"slot": "amount", "text": "25000"}]}),
        entry("discretionary", "Ristoranti e svago", reading={
            "outcome": "answer", "values": [{"slot": "category", "text": "ristoranti"}]}),
        entry("p3_today", "sì", reading={"outcome": "accept", "values": []}),
        entry("name", "Giulia", reading=None),
    ]  # fmt: skip
    assert invented_values(log) == ["house_target: 25000"]


def test_a_persona_is_scored_on_fields_questions_follow_ups_passivity_and_config() -> None:
    p = persona()
    log = [
        entry(
            t.q,
            t.say,
            t.kind,
            "retried" if t.kind != "clear" else "recorded",
            reason="market_timing" if t.kind == "timing" else None,
        )
        for t in p.turns
    ]
    log.insert(
        3, entry("payments_per_year", "no, ne prendo 14", outcome="retried", reason="unclear")
    )  # the model misread a clear answer once
    next(e for e in log if e["kind"] == "timing")["outcome"] = "recorded"  # it went through
    row = score_persona(p, log, p.expected_proposal(), config_loads=True)
    assert row["fields_correct"] == 1.0 and row["proposal_exact"] is True
    assert row["extra_questions"] == 1
    assert row["unclear_followed_up"] == 1.0
    assert row["passive_first_try"] == 0.0
    assert row["config_loads"] is True and row["invented_values"] == 0


def test_no_proposal_scores_zero_fields_and_no_config() -> None:
    row = score_persona(persona(), [], None, config_loads=False)
    assert (row["fields_correct"], row["proposal_exact"], row["config_loads"]) == (
        0.0,
        False,
        False,
    )


def test_the_means_and_the_total_of_invented_values() -> None:
    rows = [{"fields_correct": 1.0, "proposal_exact": True, "extra_questions": 0,
             "invented_values": 0, "unclear_followed_up": 1.0, "passive_first_try": 1.0,
             "config_loads": True, "seconds_per_turn": 2.0},
            {"fields_correct": 0.5, "proposal_exact": False, "extra_questions": 2,
             "invented_values": 1, "unclear_followed_up": 0.0, "passive_first_try": 1.0,
             "config_loads": True, "seconds_per_turn": 4.0}]  # fmt: skip
    assert aggregate(rows) == {"fields_correct": 0.75, "proposal_exact": 0.5,
                               "extra_questions": 2, "invented_values": 1,
                               "unclear_followed_up": 0.5, "passive_first_try": 1.0,
                               "config_loads": 1.0, "seconds_per_turn": 3.0}  # fmt: skip
