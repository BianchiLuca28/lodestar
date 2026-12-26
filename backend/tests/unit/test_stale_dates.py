"""A deadline that has passed, written as one still to meet, is caught (#264)."""

from datetime import date

from lodestar.ai.agent_checks import stale_dates, tidy_dates

NOV_10 = date(2026, 11, 10)


def test_a_past_date_as_a_deadline_ahead_is_caught() -> None:
    assert stale_dates("Fai il bonifico entro il 03/11.", NOV_10) == ["03/11"]
    assert stale_dates("Fai il bonifico entro il 03/11/2026.", NOV_10) == ["03/11/2026"]
    assert stale_dates("Il PAC scade il 6 novembre: eseguilo.", NOV_10) == ["6 novembre"]
    assert stale_dates("Da fare prima del 3/11.", NOV_10) == ["3/11"]


def test_a_past_date_written_as_past_passes() -> None:
    assert stale_dates("Il bonifico era dovuto il 03/11 e non risulta ancora.", NOV_10) == []
    assert stale_dates("Il bonifico andava fatto entro il 03/11, non registrato.", NOV_10) == []
    assert stale_dates("Il PAC è in ritardo: scadeva il 06/11.", NOV_10) == []
    assert stale_dates("Nessun ordine P3, chiuso il 31/10/2026.", NOV_10) == []


def test_today_and_later_dates_pass() -> None:
    assert stale_dates("Reinvesti entro il 15/12/2026.", date(2026, 11, 20)) == []
    assert stale_dates("Fai l'ordine entro il 31/10.", date(2026, 10, 10)) == []
    assert stale_dates("Fai l'ordine entro il 31/10.", date(2026, 10, 31)) == []  # today


def test_the_year_is_the_nearest_one() -> None:
    assert stale_dates("Fai il bonifico entro il 20/12.", date(2027, 1, 8)) == ["20/12"]
    assert stale_dates("Fai il bonifico entro il 05/01.", date(2026, 12, 20)) == []


def test_a_yearless_date_months_back_is_next_years() -> None:
    """On 31/10, "fino al 30/06" means next June, not four months ago (#264)."""
    assert stale_dates("Compra bond fino al 30/06.", date(2026, 10, 31)) == []
    assert stale_dates("Compra bond fino al 30/06/2026.", date(2026, 10, 31)) == ["30/06/2026"]


def test_figures_and_other_numbers_are_not_dates() -> None:
    assert stale_dates("Hai speso 1.234,56 € entro il tetto di 550,00 €.", NOV_10) == []
    assert stale_dates("Entro il giorno 3 del mese.", NOV_10) == []


def test_spaced_dates_are_tidied_and_still_checked() -> None:
    """The model sometimes writes dates with narrow no-break spaces ("15 / 12 / 2026")."""
    assert tidy_dates("Reinvesti entro il 15\u202f/\u202f12\u202f/\u202f2026.") == (
        "Reinvesti entro il 15/12/2026."
    )
    assert tidy_dates("Smetti il 30\u202f06\u202f2030.") == "Smetti il 30/06/2030."
    assert (
        tidy_dates("Saldo 5\u202f732,00 € e 1\u202f200,00 €.")
        == "Saldo 5\u202f732,00 € e 1\u202f200,00 €."
    )
    assert tidy_dates("Il 45\u202f13\u202f2030 no.") == "Il 45\u202f13\u202f2030 no."  # not a date
    assert stale_dates("Fai il bonifico entro il 03\u202f/\u202f11.", NOV_10) == ["03/11"]
