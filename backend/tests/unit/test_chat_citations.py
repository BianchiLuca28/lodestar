"""Chat citations (#187): only what a tool returned is kept; passages numbered, rows listed."""

import json

from lodestar.ai.chat_citations import GENERAL_LABEL, chat_citations

PASSAGES = {
    "K1": {"file": "corso.pdf", "pages": "2", "section": "2. Il fondo emergenza"},
    "K2": {"file": "corso.pdf", "pages": "5-6", "section": "5. Le obbligazioni"},
    "K3": {"file": "note.md", "pages": None, "section": "Tasse › ETF"},
}
LEDGER = json.dumps({
    "count": 2,
    "totals": {"expense": "45.50"},
    "rows": [
        {"id": 41, "date": "2026-11-03", "amount": "12.50", "note": "Pizzeria"},
        {"id": 42, "date": "2026-11-05", "amount": "33.00", "note": "Cena"},
    ],
})  # fmt: skip
RULES = json.dumps({"rules": [{"kind": "discretionary_cap", "plan_section": ["5.6"]}]})


def test_course_passages_become_numbered_references_in_order_of_first_use() -> None:
    cited = chat_citations(
        "Sei mesi di spese [fonte: K2]. Liquido [fonte: K1] e sicuro [fonte: K2].",
        [], PASSAGES, set(),
    )  # fmt: skip
    assert cited.text == "Sei mesi di spese [1]. Liquido [2] e sicuro [1]."
    assert cited.sources == [
        {"n": 1, "file": "corso.pdf", "pages": "5-6", "section": "5. Le obbligazioni"},
        {"n": 2, "file": "corso.pdf", "pages": "2", "section": "2. Il fondo emergenza"},
    ]


def test_several_passages_in_one_marker_and_invented_ids_are_dropped() -> None:
    cited = chat_citations("Vero [fonte: K1, K3, K9]. Falso [fonte: K7].", [], PASSAGES, set())
    assert cited.text == "Vero [1][2]. Falso."
    assert [s["file"] for s in cited.sources] == ["corso.pdf", "note.md"]


def test_ledger_rows_cited_by_id_are_listed_with_their_date_and_leave_the_text() -> None:
    cited = chat_citations(
        "Hai speso 12,50 € in pizzeria [movimento: 41] e altro [movimento: 99].",
        [LEDGER], {}, set(),
    )  # fmt: skip
    assert cited.text == "Hai speso 12,50 € in pizzeria e altro."
    assert cited.transactions == [
        {"id": 41, "date": "2026-11-03", "amount": "12.50", "note": "Pizzeria"}
    ]


def test_plan_rules_and_sections_resolve_as_for_the_plan_agent() -> None:
    cited = chat_citations(
        "Sei nel limite [regola: discretionary_cap] [§5.6].", [RULES], {}, {"5.6"}
    )
    assert cited.text == "Sei nel limite (§5.6)."
    assert (cited.rules, cited.sections) == (["discretionary_cap"], ["5.6"])


def test_an_answer_citing_nothing_is_labelled_as_general_knowledge() -> None:
    assert chat_citations("La duration misura il rischio.", [], {}, set()).general
    assert not chat_citations("Vero [fonte: K1].", [], PASSAGES, set()).general
    assert "conoscenza generale" in GENERAL_LABEL.lower()


def test_other_bracketed_citations_never_reach_the_user() -> None:
    cited = chat_citations(
        "Testo [fonte: corso.pdf p. 2] [movimento: pizzeria].", [], PASSAGES, set()
    )
    assert cited.text == "Testo."


MONTH = json.dumps({
    "filters": {"date_from": "2026-10-01", "date_to": "2026-10-31"},
    "count": 58,
    "totals": {"expense": "1676.57", "income": "2100.00", "transfer": "700.00",
               "uncounted_expense": "16000.00", "uncounted_income": "0.00"},
    "rows": [],
})  # fmt: skip
CINEMA = json.dumps({
    "filters": {"category": "🎬 Svago", "date_from": "2026-10-01"},
    "count": 1, "totals": {"expense": "9.00"}, "rows": [],
})  # fmt: skip


def test_a_ledger_query_whose_total_the_answer_gives_is_cited_with_its_filters() -> None:
    cited = chat_citations("A ottobre hai speso 1.676,57 €.", [MONTH, CINEMA, MONTH], {}, set())

    assert cited.ledger == [
        {"filters": {"date_from": "2026-10-01", "date_to": "2026-10-31"}, "count": 58}
    ]  # once, and not the query whose figures the answer does not use
    assert not cited.general


def test_invented_citation_tags_are_removed() -> None:
    cited = chat_citations(
        "Hai speso 1.676,57 € [totale: 1676.57]. Ottobre [periodo: 2026-10] è chiuso.",
        [MONTH], {}, set(),
    )  # fmt: skip
    assert cited.text == "Hai speso 1.676,57 €. Ottobre è chiuso."
    bare = chat_citations("Hai speso 1.676,57 € [totals]. Vedi [1].", [MONTH], {}, set())
    assert bare.text == "Hai speso 1.676,57 €. Vedi [1]."  # a bare word goes, a number stays


def test_a_ledger_query_is_cited_when_the_answer_gives_one_of_its_rows_amounts() -> None:
    rent = json.dumps({
        "filters": {"category": "🏡 Affitto"}, "count": 10,
        "totals": {"expense": "6000.00"},
        "rows": [{"id": 7, "date": "2026-10-01", "amount": "600.00", "note": "Affitto"}],
    })  # fmt: skip
    cited = chat_citations("Paghi 600,00 € al mese.", [rent], {}, set())
    assert cited.ledger == [{"filters": {"category": "🏡 Affitto"}, "count": 10}]


def test_manual_passages_are_cited_and_numbered_with_the_course_ones() -> None:
    """#194: [fonte: M1] cites the manual; an id no search_manual returned is dropped."""
    passages = {
        **PASSAGES,
        "M1": {"file": "pages/inbox.md", "pages": None, "section": "Inbox › Draft statuses",
               "source": "manual"},
        "M2": {"file": "pages/chat.md", "pages": None, "section": "Chat", "source": "manual"},
    }  # fmt: skip
    cited = chat_citations(
        "Si approva dall'Inbox [fonte: M1]. Sei mesi [fonte: K1]. Mai [fonte: M9].",
        [], passages, set(),
    )  # fmt: skip
    assert cited.text == "Si approva dall'Inbox [1]. Sei mesi [2]. Mai."
    assert [(s["n"], s["file"], s.get("source")) for s in cited.sources] == [
        (1, "pages/inbox.md", "manual"),
        (2, "corso.pdf", None),
    ]
    assert not cited.general
