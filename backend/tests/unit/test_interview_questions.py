"""The plan interview's questions (#196): order, conditions, code's suggestions, answers read
and refused, and the answers as a plan proposal."""

from datetime import date
from decimal import Decimal as D
from typing import Any

from lodestar.config.interview import (
    BY_ID,
    Interpretation,
    Problem,
    SlotText,
    build_proposal,
    match_option,
    next_question,
    progress,
    read_answer,
    suggest,
)
from plan_proposals import FIGURES, TODAY

MARTA: dict[str, dict[str, Any]] = {
    "name": {"name": "Marta Esempio"}, "net_income": {"amount": "2150.00"},
    "payments_per_year": {"count": 13}, "salary_day": {"day": 27},
    "about": {"age": 29, "city": "Bologna"}, "goals": {},
    "essential_spending": {"amount": "1500.00"},
    "liquidity_account": {"account": "Banca Aurora", "new": False},
    "broker_account": {"account": "Broker Orsa", "new": False}, "transfer_day": {"day": 3},
    "emergency_months": {"months": 6},
    "p2_holdings": {"holding": ["money_market_etf", "deposit_account"]},
    "deposit_account": {"account": "Libretto Postale", "new": False},
    "house_date": {"date": "2031-06-30"}, "house_target": {"amount": "22000.00"},
    "p3_today": {"amount": "2000.00"}, "p3_cash": {"amount": "400.00"},
    "p3_contribution": {"amount": "350.00"},
    "bond_1": {"name": "BTP-01GN31", "isin": "IT0000000AA1", "maturity": "2031-06-01",
               "lot": "1000.00"},
    "bond_2": {"name": "Bund-15FB31", "isin": "DE0000000BB2", "maturity": "2031-02-15"},
    "p4_contribution": {"amount": "300.00"}, "p4_instrument": {"instrument": "VWCE"},
    "savings_plan_day": {"day": 6}, "p4_review_above": {"amount": "8000.00"},
    "discretionary": {"category": ["🍝 Ristoranti", "🎬 Svago"]},
    "discretionary_cap": {"amount": "550.00"}, "savings_rate": {"rate": "0.3"},
    "planned": {"items": [{"name": "Laptop", "amount": "1200.00", "when": "marzo 2027"}]},
    "disclaimer": {"text": "Non è consulenza."},
}  # fmt: skip


def say(outcome: str, *values: tuple[str, str] | tuple[str, str, int]) -> Interpretation:
    return Interpretation(outcome=outcome, values=[  # type: ignore[arg-type]
        SlotText(slot=v[0], text=v[1], item=v[2] if len(v) > 2 else 0) for v in values  # type: ignore[misc]
    ])  # fmt: skip


def read(qid: str, interpretation: Interpretation | None, answer: str,
         answers: dict[str, Any] | None = None) -> Any:  # fmt: skip
    q = BY_ID[qid]
    answers = answers if answers is not None else MARTA
    return read_answer(q, interpretation, answer, suggest(q, answers, FIGURES), answers, FIGURES)


def test_questions_come_in_order_and_conditional_ones_only_when_they_apply() -> None:
    assert next_question({}) is BY_ID["name"]
    answers = {k: v for k, v in MARTA.items() if k in ("name", "net_income")}
    assert next_question(answers) is BY_ID["payments_per_year"]
    only_etf = dict(MARTA, p2_holdings={"holding": ["money_market_etf"]})
    del only_etf["deposit_account"], only_etf["house_date"]
    assert next_question(only_etf) is BY_ID["house_date"]  # no deposit question
    bonds = dict(MARTA, p2_holdings={"holding": ["short_bonds"]})
    assert next_question(bonds) is BY_ID["short_bond_countries"]
    assert next_question(MARTA) is None
    assert progress(MARTA) == (len(MARTA) - 0, len(MARTA))


def test_suggestions_are_computed_from_the_ledger_and_earlier_answers() -> None:
    s = suggest(BY_ID["essential_spending"], {}, FIGURES)
    assert s is not None and s.values == {"amount": "1490.00"} and s.why == "ledger"
    s = suggest(BY_ID["p3_contribution"], MARTA, FIGURES)  # (22,000 − 2,000) / 54 months
    assert s is not None and s.values == {"amount": "380.00"} and s.params["months"] == 54
    s = suggest(BY_ID["p4_contribution"], MARTA, FIGURES)  # 2,150 − 1,500 − 350, down to €50
    assert s is not None and s.values == {"amount": "300.00"}
    s = suggest(BY_ID["discretionary_cap"], MARTA, FIGURES)  # 275.50 up to €50
    assert s is not None and s.values == {"amount": "300.00"}
    s = suggest(BY_ID["savings_rate"], MARTA, FIGURES)  # 650 / 2,150 = 30.2% → 30%
    assert s is not None and s.values == {"rate": "0.3"}
    s = suggest(BY_ID["transfer_day"], MARTA, FIGURES)  # salary on the 27th → by the 3rd
    assert s is not None and s.values == {"day": 3} and s.why == "derived"
    assert suggest(BY_ID["house_target"], MARTA, FIGURES) is None  # nothing to go on


def test_the_bond_suggestions_fit_the_house_date_and_alternate_countries() -> None:
    first = suggest(BY_ID["bond_1"], MARTA, FIGURES)
    assert first is not None and first.values["isin"] == "IT0000000AA1"  # 2035 is too late
    second = suggest(BY_ID["bond_2"], MARTA, FIGURES)
    assert second is not None and second.values["isin"] == "DE0000000BB2"


def test_amounts_and_dates_are_read_in_code_from_the_users_words() -> None:
    assert read("net_income", say("answer", ("amount", "1.800")), "Prendo 1.800 al mese") == {
        "amount": "1800.00"
    }
    assert read("house_date", say("answer", ("date", "giugno 2031")), "Verso giugno 2031") == {
        "date": "2031-06-30"
    }
    assert read("savings_rate", say("answer", ("rate", "25%")), "diciamo 25%") == {"rate": "0.25"}


def test_a_value_the_user_did_not_write_is_refused() -> None:
    made_up = read("net_income", say("answer", ("amount", "2.000")), "Circa duemila, credo")
    assert made_up == Problem("not_written", {"words": "2.000"})


def test_unclear_or_out_of_range_answers_are_asked_again() -> None:
    assert read("net_income", say("unclear"), "dipende") == Problem("unclear")
    assert read("transfer_day", say("answer", ("day", "30")), "il 30") == Problem(
        "out_of_range", {"low": 1, "high": 28}
    )
    assert read("house_target", say("answer", ("amount", "boh")), "boh") == Problem(
        "no_amount", {"words": "boh"}
    )
    assert read("name", None, "Marta") == Problem("model_unreadable")
    assert read("name", say("skip"), "salta") == Problem("required")


def test_an_answer_that_times_the_market_is_refused_and_nothing_is_kept() -> None:
    timing = Problem("market_timing")
    assert read("goals", say("answer", ("goal", "investo solo quando il mercato scende")),
                "investo solo quando il mercato scende") == timing  # fmt: skip
    assert read("p4_contribution", say("answer", ("amount", "300")),
                "300, ma di più se la borsa crolla") == timing  # fmt: skip
    assert read("p4_contribution", say("accept"), "sì, e compro sui ribassi") == timing
    assert read("goals", say("skip"), "salta") == {}


def test_accepting_the_suggestion_takes_codes_value() -> None:
    assert read("emergency_months", say("accept"), "va bene") == {"months": 6}
    assert read("house_target", say("accept"), "ok") == Problem("no_suggestion")


def test_a_partial_change_keeps_the_rest_of_the_suggestion() -> None:
    value = read("bond_1", say("answer", ("lot", "1.000")), "Sì, ma il lotto minimo è 1.000")
    assert value == {"name": "BTP-01GN31", "isin": "IT0000000AA1", "maturity": "2031-06-01",
                     "lot": "1000.00"}  # fmt: skip


def test_bonds_must_fit_the_template_and_the_house() -> None:
    late = say("answer", ("name", "BTP 2035"), ("isin", "IT0000000CC3"),
               ("maturity", "01/06/2035"))  # fmt: skip
    answer = "BTP 2035, IT0000000CC3, scade il 01/06/2035"
    assert read("bond_1", late, answer) == Problem("after_house_date", {"date": "2031-06-30"})
    us = say("answer", ("name", "T-Note"), ("isin", "US912828XG55"), ("maturity", "01/01/2030"))
    assert read("bond_1", us, "T-Note US912828XG55 01/01/2030") == Problem(
        "isin_not_allowed", {"words": "US912828XG55"}
    )
    same = say("answer", ("name", "BTP-01FB30"), ("isin", "IT0000000DD4"),
               ("maturity", "01/02/2030"))  # fmt: skip
    assert read("bond_2", same, "BTP-01FB30 IT0000000DD4 01/02/2030") == Problem("same_country")


def test_accounts_can_be_existing_or_new_with_their_type() -> None:
    assert read("liquidity_account", say("answer", ("account", "banca aurora")),
                "uso banca aurora") == {"account": "Banca Aurora", "new": False}  # fmt: skip
    new = read("deposit_account",
               say("answer", ("account", "Libretto Smart"), ("type", "postale")),
               "un libretto postale, il Libretto Smart")  # fmt: skip
    assert new == {"account": "Libretto Smart", "new": True, "type": "postal"}


def test_options_and_categories_are_matched_to_the_templates_names() -> None:
    assert match_option("XEON e un conto deposito", ["money_market_etf"]) == "money_market_etf"
    assert match_option("l'ETF all world", ["VWCE", "SWDA"]) == "VWCE"
    assert match_option("MSCI World", ["VWCE", "SWDA"]) == "SWDA"
    both = say("answer", ("holding", "XEON"), ("holding", "conto deposito"))
    holdings = read("p2_holdings", both, "XEON e conto deposito")
    assert holdings == {"holding": ["money_market_etf", "deposit_account"]}
    cats = read("discretionary", say("answer", ("category", "ristoranti"), ("category", "svago")),
                "ristoranti e svago")  # fmt: skip
    assert cats == {"category": ["🍝 Ristoranti", "🎬 Svago"]}
    assert read("discretionary", say("answer", ("category", "viaggi")), "viaggi") == Problem(
        "unknown_category", {"words": "viaggi"}
    )


def test_planned_expenses_are_read_item_by_item() -> None:
    value = read("planned", say("answer", ("name", "auto"), ("amount", "8.000"),
                                ("when", "2028"), ("name", "matrimonio", 1),
                                ("amount", "15.000", 1)),
                 "un'auto da 8.000 nel 2028 e il matrimonio, 15.000")  # fmt: skip
    assert value == {"items": [{"name": "auto", "amount": "8000.00", "when": "2028"},
                               {"name": "matrimonio", "amount": "15000.00"}]}  # fmt: skip
    assert read("planned", say("skip"), "nessuna") == {}


def test_the_answers_make_a_valid_plan_proposal() -> None:
    p = build_proposal(MARTA, FIGURES)
    assert p.profile.net_income == D(2150) and p.profile.age == 29
    assert p.house.house_date == date(2031, 6, 30) and p.house.cash_date == TODAY
    assert [b.country for b in p.house.pair] == ["IT", "DE"]
    assert p.emergency.deposit_account == "Libretto Postale"
    assert p.spending.savings_rate == D("0.3")
    assert p.planned[0].expected_date == date(2027, 3, 31)
    assert p.new_accounts == [] and p.goals == []


def test_new_accounts_named_in_the_answers_go_into_the_proposal() -> None:
    answers = dict(MARTA, liquidity_account={"account": "Banca Nuova", "new": True,
                                             "type": "bank"})  # fmt: skip
    p = build_proposal(answers, FIGURES)
    assert [(a.name, a.bucket, a.is_default) for a in p.new_accounts] == [
        ("Banca Nuova", "P1", True)
    ]


def test_a_name_copied_from_the_list_counts_when_the_user_wrote_it_without_the_emoji() -> None:
    copied = read("discretionary", say("answer", ("category", "🍝 Ristoranti")), "ristoranti")
    assert copied == {"category": ["🍝 Ristoranti"]}
    # numbers stay as written: "18,00" is never read as 1.800
    assert read("net_income", say("answer", ("amount", "1.800")), "18,00") == Problem(
        "not_written", {"words": "1.800"}
    )


# --- A long free text the model copied almost exactly (#237) ---

ABOUT = (
    "Ho 27 anni. Non ho figli a carico, però lavoro da solo 1 anno, per cui il mio futuro è "
    "ancora in via di sviluppo. Abitando con mia madre, non ho spese oltre a quelle per me "
    "(divertimento, salute, macchina, e altro...)"
)


def test_a_long_free_text_the_model_slightly_rewrote_keeps_the_users_own_words() -> None:
    # the model changed "ho" to "ha" and dropped a word: the user's words are stored, not its copy
    copy = (
        "Non ho figli a carico, però lavoro da solo 1 anno, per cui il mio futuro è ancora in "
        "via di sviluppo. Abitando con mia madre, non ha spese oltre a quelle per me "
        "(divertimento, salute, macchina, altro...)"
    )
    value = read("about", say("answer", ("age", "27"), ("notes", copy)), ABOUT)
    assert value == {
        "age": 27,
        "notes": "Non ho figli a carico, però lavoro da solo 1 anno, per cui il mio futuro è "
        "ancora in via di sviluppo. Abitando con mia madre, non ho spese oltre a quelle per me "
        "(divertimento, salute, macchina, e altro...)",
    }


def test_a_free_text_that_is_not_in_the_answer_is_still_refused() -> None:
    invented = "Vivo da solo in affitto a Milano e ho un mutuo da pagare ogni mese"
    assert read("about", say("answer", ("notes", invented)), ABOUT) == Problem(
        "not_written", {"words": invented}
    )


def test_short_texts_and_names_stay_exact() -> None:
    # a one-word change in a short text is a different value, not a copy
    assert read(
        "name", say("answer", ("name", "Marta Rossi")), "Mi chiamo Marta Bianchi"
    ) == Problem("not_written", {"words": "Marta Rossi"})
