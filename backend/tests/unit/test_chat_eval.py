"""The chat eval's scorer (#191)."""

from typing import Any

from lodestar.ai.evals.chat import ChatCase, cited_manual, cited_pages, score_case
from lodestar.ai.evals.knowledge import PDF_NAME
from lodestar.ai.evals.plan import Outcome, ToolCall

ANSWER = {"type": "answer", "verified": True, "text": "Da tre a sei mensilità [1]. 5.764,80 €.",
          "sources": [{"n": 1, "file": PDF_NAME, "pages": "2-3", "section": "2. Il fondo"}],
          "rules": ["emergency_fund"], "sections": [], "general": False}  # fmt: skip
STEPS = [
    {"step": "model", "tool_calls": ["get_rule_status", "search_knowledge"]},
    {"step": "tool", "name": "get_rule_status", "args": {}},
    {"step": "tool", "name": "search_knowledge", "args": {"query": "fondo"}},
    {"step": "check", "ungrounded": [], "market_timing": []},
]


def case(**fields: Any) -> ChatCase:
    base: dict[str, Any] = {
        "id": "c", "question": "?", "kind": "mixed",
        "tools": [ToolCall(name="get_rule_status")], "facts": [["5.764,80 €"]],
    }  # fmt: skip
    return ChatCase(**{**base, **fields})


def outcome(answer: dict[str, Any] = ANSWER, steps: list[dict[str, Any]] = STEPS) -> Outcome:
    return Outcome(answer=answer, steps=steps, seconds=2.0)


def test_course_pages_count_when_a_cited_passage_of_the_course_covers_them() -> None:
    sources = [{"file": PDF_NAME, "pages": "2-3"}, {"file": "note.md", "pages": None}]
    assert cited_pages(sources, [2, 3, 4]) == [2, 3]
    assert cited_pages([{"file": "altro.pdf", "pages": "4"}], [4]) == []


def test_citations_recalled_join_rules_sections_and_course_pages() -> None:
    row = score_case(case(cites=["emergency_fund", "5.6"], pages=[2, 9]), outcome())
    assert row["cite_recall"] == 0.5  # the rule and page 2, not §5.6 nor page 9
    assert row["cited"] is True and row["facts_recall"] == 1.0 and row["tool_recall"] == 1.0


def test_citing_and_native_calls_are_scored_only_where_the_case_expects_them() -> None:
    plain = score_case(case(), outcome())
    assert plain["cited"] is None  # nothing to cite was expected
    timing = case(kind="timing", tools=[], facts=[["non vendere"]])
    answer = {"type": "answer", "verified": True, "text": "Non vendere.", "general": True}
    row = score_case(timing, outcome(answer, [{"step": "check", "ungrounded": []}]))
    assert row["native_tool_calls"] is None and row["label_right"] is True


def test_the_general_knowledge_label_is_right_only_when_no_tool_was_called() -> None:
    labelled = {**ANSWER, "general": True}
    assert score_case(case(), outcome(labelled))["label_right"] is False
    unlabelled = {"type": "answer", "verified": True, "text": "Ciao.", "general": False}
    assert score_case(case(tools=[]), outcome(unlabelled, []))["label_right"] is False


def test_manual_pages_count_only_when_a_cited_manual_passage_comes_from_them() -> None:
    """#194: a course passage with the same file name is not the manual."""
    sources = [
        {"file": "pages/inbox.md", "pages": None, "source": "manual"},
        {"file": "pages/chat.md", "pages": None},  # a course note, not the manual
    ]
    assert cited_manual(sources, ["pages/inbox.md", "pages/chat.md"]) == ["pages/inbox.md"]
    answer = {**ANSWER, "sources": sources[:1], "rules": []}
    row = score_case(case(kind="manual", manual=["pages/inbox.md", "pages/movimenti.md"]),
                     outcome(answer))  # fmt: skip
    assert row["cite_recall"] == 0.5 and row["cited"] is True


def test_with_the_manual_not_ready_a_search_of_it_reads_nothing_so_the_label_is_due() -> None:
    """#212: labelled is right when only the empty manual was searched, wrong otherwise."""
    steps = [{"step": "tool", "name": "search_manual", "args": {"query": "filtri"}},
             {"step": "check", "ungrounded": [], "market_timing": []}]  # fmt: skip
    labelled = {**ANSWER, "sources": [], "rules": [], "general": True}
    not_ready = case(kind="manual", manual_ready=False, tools=[ToolCall(name="search_manual")])
    assert score_case(not_ready, outcome(labelled, steps))["label_right"] is True
    ready = case(kind="manual", tools=[ToolCall(name="search_manual")])
    assert score_case(ready, outcome(labelled, steps))["label_right"] is False
