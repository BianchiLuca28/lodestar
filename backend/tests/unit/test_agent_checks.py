from decimal import Decimal

import pytest

from lodestar.ai.agent_checks import citations, figures, market_timing, ungrounded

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
