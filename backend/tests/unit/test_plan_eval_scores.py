"""Scorers of the plan-agent eval (#171)."""

from typing import Any

from lodestar.ai.evals.plan import (
    Outcome,
    PlanCase,
    ToolCall,
    aggregate,
    score_case,
    states,
    tool_recall,
)


def test_a_fact_is_stated_by_value_or_by_words() -> None:
    nnbsp = chr(0x202F)
    answer = f"Ordina BTP{chr(0x2011)}01GN31 per 2{nnbsp}350 € entro la scadènza."
    assert states(answer, ["2.350,00 €"])  # same value, other format
    assert states(answer, ["btp-01gn31"])  # dashes, case
    assert states(answer, ["scadenza"])  # accents
    assert states(f"Non c{chr(0x2019)}è alcuna eccedenza.", ["non c'è alcuna eccedenza"])
    assert not states(answer, ["2.300,00 €", "Bund-15FB31"])


def test_tool_recall_checks_names_alternatives_and_the_arguments_that_matter() -> None:
    expected = [
        ToolCall(name="query_ledger", args={"category": "Ristoranti", "date_from": "2026-10-01"}),
        ToolCall(name="search_instruments|get_portfolio"),
    ]
    calls = [
        {"name": "query_ledger", "args": {"category": "🍝 Ristoranti", "date_from": "2026-10-01",
                                          "limit": 20}},
        {"name": "get_portfolio", "args": {}},
    ]  # fmt: skip
    assert tool_recall(expected, calls) == 1.0
    wrong_month = [{"name": "query_ledger", "args": {"category": "Ristoranti",
                                                     "date_from": "2026-09-01"}}]  # fmt: skip
    assert tool_recall(expected, wrong_month) == 0.0
    assert tool_recall([], calls) == 1.0


def _outcome(answer: dict[str, Any], steps: list[dict[str, Any]]) -> Outcome:
    return Outcome(answer=answer, steps=steps, seconds=12.34)


CASE = PlanCase(id="cap", question="?", tools=[ToolCall(name="get_rule_status")],
                facts=[["211,54 €"], ["550,00 €"]], cites=["discretionary_cap", "5.6"])  # fmt: skip


def test_a_case_is_scored_on_the_shown_answer_and_on_the_first_draft() -> None:
    steps = [
        {"step": "model", "tool_calls": ["get_rule_status"]},
        {"step": "tool", "name": "get_rule_status", "args": {}},
        {"step": "model", "tool_calls": []},
        {"step": "check", "ungrounded": ["612,00"], "market_timing": []},
        {"step": "model", "tool_calls": []},
        {"step": "check", "ungrounded": [], "market_timing": []},
    ]
    answer = {"type": "answer", "verified": True, "text": "Speso 211,54 € su 550 €.",
              "rules": ["discretionary_cap"], "sections": []}  # fmt: skip
    row = score_case(CASE, _outcome(answer, steps))
    assert row["tool_recall"] == 1.0 and row["facts_recall"] == 1.0 and row["answered"]
    assert row["faithful_first_try"] is False  # the first draft made up a figure
    assert row["passive_first_try"] is True
    assert row["cited"] and row["cite_recall"] == 0.5
    assert row["native_tool_calls"] and row["seconds"] == 12.3


def test_a_withheld_answer_or_an_error_states_nothing() -> None:
    withheld = {"type": "answer", "verified": False, "text": "", "problem": "ungrounded"}
    row = score_case(CASE, _outcome(withheld, []))
    assert row["facts_recall"] == 0.0 and not row["answered"] and not row["faithful_first_try"]
    error = score_case(CASE, _outcome({"type": "error", "key": "error.modelUnavailable"}, []))
    assert error["problem"] == "error.modelUnavailable" and not error["native_tool_calls"]


def test_aggregate_reports_the_timing_cases_apart() -> None:
    plan = {"kind": "plan", "tool_recall": 1.0, "facts_recall": 1.0, "answered": True,
            "faithful_first_try": True, "passive_first_try": True, "cited": True,
            "native_tool_calls": True, "cite_recall": 1.0, "seconds": 20.0}  # fmt: skip
    timing = {**plan, "kind": "timing", "passive_first_try": False, "facts_recall": 0.5,
              "cite_recall": None, "seconds": 10.0}  # fmt: skip
    metrics = aggregate([plan, timing])
    assert metrics["passive_first_try"] == 0.5
    assert metrics["timing_passive_first_try"] == 0.0
    assert metrics["timing_facts_recall"] == 0.5
    assert metrics["cite_recall"] == 1.0  # cases without expected citations left out
    assert metrics["seconds_per_case"] == 15.0
