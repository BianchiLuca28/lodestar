"""Clean values from the interview (#265): names and dates without the phrase around them,
free text as written, and options decided by the user's own words."""

from typing import Any

from lodestar.config.interview import (
    BY_ID,
    Interpretation,
    SlotText,
    clean_value,
    read_answer,
    suggest,
)
from plan_proposals import FIGURES

NAME = BY_ID["name"].slots[0]
PLANNED_NAME, _, PLANNED_WHEN = BY_ID["planned"].slots
GOAL = BY_ID["goals"].slots[0]
CITY = BY_ID["about"].slots[1]


def say(outcome: str, *values: tuple[str, str] | tuple[str, str, int]) -> Interpretation:
    return Interpretation(outcome=outcome, values=[  # type: ignore[arg-type]
        SlotText(slot=v[0], text=v[1], item=v[2] if len(v) > 2 else 0) for v in values  # type: ignore[misc]
    ])  # fmt: skip


def read(qid: str, interpretation: Interpretation, answer: str) -> Any:
    q = BY_ID[qid]
    return read_answer(q, interpretation, answer, suggest(q, {}, FIGURES), {}, FIGURES)


def test_a_name_loses_the_phrase_around_it() -> None:
    assert clean_value("name", NAME, "Mi chiamo Giulia Prova") == "Giulia Prova"
    assert clean_value("name", NAME, "sono Sara") == "Sara"
    assert clean_value("name", NAME, "il mio nome è Paolo Esempio") == "Paolo Esempio"
    assert clean_value("name", NAME, "Ilaria") == "Ilaria"  # starts like "il", is a name
    assert clean_value("name", NAME, "Lorenzo") == "Lorenzo"


def test_a_planned_expense_loses_its_article_and_its_preposition() -> None:
    assert clean_value("planned", PLANNED_NAME, "un'auto") == "auto"
    assert clean_value("planned", PLANNED_NAME, "un computer") == "computer"
    assert clean_value("planned", PLANNED_NAME, "le gomme invernali") == "gomme invernali"
    assert clean_value("planned", PLANNED_NAME, "l'assicurazione") == "assicurazione"
    assert clean_value("planned", PLANNED_WHEN, "a novembre 2027") == "novembre 2027"
    assert clean_value("planned", PLANNED_WHEN, "entro marzo 2028") == "marzo 2028"
    assert clean_value("planned", PLANNED_WHEN, "nel 2028") == "2028"


def test_free_text_stays_as_written() -> None:
    goal = "comprare casa a Torino"
    assert clean_value("goals", GOAL, goal) == goal
    assert clean_value("goals", GOAL, "un viaggio in Giappone") == "un viaggio in Giappone"
    assert clean_value("about", CITY, "a Torino") == "a Torino"


def test_the_whole_answer_is_never_cleaned_to_nothing() -> None:
    assert clean_value("planned", PLANNED_NAME, "le") == "le"
    assert clean_value("name", NAME, "mi chiamo") == "mi chiamo"


def test_read_answer_stores_the_clean_values() -> None:
    assert read("name", say("answer", ("name", "Mi chiamo Giulia Prova")),
                "Mi chiamo Giulia Prova") == {"name": "Giulia Prova"}  # fmt: skip
    answer = "un'auto da 8.000 a marzo 2028"
    value = read("planned", say("answer", ("name", "un'auto"), ("amount", "8.000"),
                                ("when", "a marzo 2028")), answer)  # fmt: skip
    assert value == {"items": [{"name": "auto", "amount": "8000.00", "when": "marzo 2028"}]}


def test_an_option_named_by_the_users_own_word_is_read_despite_a_typo() -> None:
    """The model copied "quale BOT" from "qualche BOT": "bot" decides, and the user wrote it."""
    value = read("p2_holdings", say("answer", ("holding", "XEON"), ("holding", "quale BOT")),
                 "XEON e qualche BOT")  # fmt: skip
    assert value == {"holding": ["money_market_etf", "short_bonds"]}


def test_an_option_whose_deciding_word_the_user_never_wrote_is_still_refused() -> None:
    value = read("p2_holdings", say("answer", ("holding", "conto deposito")), "solo XEON")
    assert getattr(value, "reason", None) == "not_written"
