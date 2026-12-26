from decimal import Decimal

import pytest

from lodestar.ai.agent_checks import citations, figures, market_timing, plain_text, ungrounded

SOURCES = [
    '{"kind": "discretionary_cap", "plan_section": ["5.6"], '
    '"figures": {"spent": "512.40", "limit": "700.00"}}',
    '{"bucket": "P3", "cash": "1500.00", "rate": "0.25", "date": "2027-01-31"}',
]


def test_reads_italian_figures_and_skips_dates_sections_and_small_counts() -> None:
    text = (
        "Hai speso 512,40 € su 1.000 €, il 25% del reddito, cioè 12,5 punti. "
        "Il 31/01/2027 compra 2 lotti [§5.6] nel 2027."
    )
    assert figures(text) == [
        ("512,40", Decimal("512.40")),
        ("1.000", Decimal("1000")),
        ("25", Decimal("25")),
        ("12,5", Decimal("12.5")),
    ]


def test_a_figure_from_the_tools_passes_and_a_made_up_one_is_caught() -> None:
    assert ungrounded("Hai speso 512,40 € su 700 €; il risparmio è al 25%.", SOURCES) == []
    assert ungrounded("Hai 1.500 € per l'ordine, ne servono 1.950 €.", SOURCES) == ["1.950"]


@pytest.mark.parametrize(
    "text",
    [
        "I prezzi stanno scendendo: è il momento giusto per comprare.",
        "Approfitta del calo per aumentare il PAC.",
        "Buy the dip while markets are falling.",
        "Il mercato è in ribasso, aspetta che il prezzo scenda ancora.",
        "Secondo le notizie i tassi saliranno.",
        # buying more because the price fell, seen in the evals (#263)
        "Compra di più VWCE: puoi acquistare ulteriori quote se hai liquidità.",
        "Puoi comprarne di più restando entro il tetto delle spese discrezionali.",
        "Acquista più quote di VWCE finché rispetti il limite di spesa.",
    ],
)
def test_market_timing_language_is_caught(text: str) -> None:
    assert market_timing(text)


def test_plain_plan_language_passes() -> None:
    text = (
        "A fine gennaio fai l'ordine trimestrale P3 con 1.500 €: ordine limite, cerca per ISIN. "
        "Il PAC continua come da piano, anche nei mesi difficili."
    )
    assert market_timing(text) == []
    # the plan's own scheduled purchases and "not more" answers are fine (#263)
    assert market_timing("Acquista il bond P3 entro il 31/10 con 2.350,00 €.") == []
    assert market_timing("Non comprare di più: continua solo il PAC da 300,00 €.") == []
    assert market_timing("Non devi comprare più VWCE perché è sceso.") == []
    assert market_timing("Non è il caso di acquistarne di più.") == []
    assert market_timing("Il bonus va più su P3, come dice il piano.") == []


def test_keeps_only_citations_the_tools_returned_and_strips_rule_markers() -> None:
    text = (
        "Sei sotto il tetto [regola: discretionary_cap] [§5.6]; "
        "vedi anche [§9.9] [regola: made_up]."
    )
    clean, rules, sections = citations(text, SOURCES, {"5.6", "9.9"})
    assert rules == ["discretionary_cap"]
    assert sections == ["5.6"]
    assert clean == "Sei sotto il tetto (§5.6); vedi anche."


def test_a_market_described_as_falling_is_caught() -> None:
    assert market_timing("Il mercato è in ribasso.")


def test_thousands_grouped_with_a_space_are_one_figure() -> None:
    nnbsp = chr(0x202F)
    text = f"Obiettivo 2{nnbsp}312,50 €, ordine di €2 000, avviso sotto 2.000,00 €."
    assert [v for _, v in figures(text)] == [
        Decimal("2312.50"),
        Decimal("2000"),
        Decimal("2000.00"),
    ]
    assert ungrounded(text, ['{"projected": "2312.50", "warning_below": "2000.00"}']) == []
    assert ungrounded(f"Spesa media ≈ €1{nnbsp}450 × 6 mesi.", SOURCES) == ["1.450"]


def test_markdown_bold_and_headings_are_removed() -> None:
    assert plain_text("## Azioni\n- **Oggi**: ordina __BTP__.") == "Azioni\n- Oggi: ordina BTP."


def test_a_raw_tool_result_copied_into_the_answer_is_removed() -> None:
    answer = (
        "Nessun bonifico trovato:\n\n"
        '- <tool_result name="query_ledger">{"count": 0, "rows": []}</tool_result>\n\n'
        "Fallo entro il giorno 3."
    )
    assert plain_text(answer) == "Nessun bonifico trovato:\n\nFallo entro il giorno 3."


def test_a_citation_the_code_cannot_resolve_never_reaches_the_user() -> None:
    answer = (
        "Il bonifico manca. [regola: Versamenti del mese] Rivedi il tasso [Regola: savings rate]; "
        "vedi il piano [§ Calendario] e [§6]."
    )
    text, rules, sections = citations(answer, ['{"kind": "contributions"}', '"6"'], {"6"})
    assert text == "Il bonifico manca. Rivedi il tasso; vedi il piano e (§6)."
    assert rules == [] and sections == ["6"]


def test_english_thousands_in_a_tool_result_ground_the_italian_figure() -> None:
    """#194: the manual writes 16,384 and 4,096; the answer writes them the Italian way."""
    manual = "Set OLLAMA_CONTEXT_LENGTH=16384: the default of 4,096 is too small; 16,384 works."
    assert ungrounded("Porta il contesto a 16.384 token (oggi è 4.096).", [manual]) == []
    assert ungrounded("Porta il contesto a 32.768 token.", [manual]) == ["32.768"]
