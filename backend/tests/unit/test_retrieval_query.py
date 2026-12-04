import pytest

from lodestar.ai.retrieval import bank_search_text, search_text


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("benzina 20,13", "benzina"),
        ("zi nenè 5 giorni fa 30,50", "zi nenè"),
        ("€6,50 aperitivo", "aperitivo"),
        ("affitto novembre 1.234,50 euro", "affitto"),
        ("il 25 settembre 51,90 parati vernice", "parati vernice"),
        ("pane e salsa barbecue 4,69 il 11", "pane e salsa barbecue"),
        ("ieri cinema 8 euro", "cinema"),
        ("domenica scorsa concerto 25", "concerto"),
        ("cinema il 28/10 9 euro", "cinema"),
        ("acquisto 6 titoli di stato 16932,37", "acquisto 6 titoli di stato"),
        ("l'altro ieri treno per bologna 9,80", "treno per bologna"),
    ],
)
def test_amounts_and_date_words_are_left_out_of_the_search(message: str, expected: str) -> None:
    assert search_text(message) == expected


def test_a_message_of_only_numbers_keeps_its_text() -> None:
    assert search_text("35,01") == "35,01"


ACCOUNTS = ("Banca Aurora", "Contanti", "Libretto Postale")


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("colazione 3,00 il 30 contanti", "colazione"),
        ("maglia ovvio 18,00 contanti", "maglia ovvio"),
        ("commissione assegno libretto postale 14", "commissione assegno"),
        ("benzina pagata con aurora 20", "benzina pagata"),
    ],
)
def test_account_words_are_left_out_of_the_search(message: str, expected: str) -> None:
    assert search_text(message, ACCOUNTS) == expected


def test_a_message_of_only_an_account_keeps_its_text() -> None:
    assert search_text("contanti 50", ACCOUNTS) == "contanti 50"


CARD_DETAILS = (
    "Effettuato Il 16/11/2026 Alle Ore 2015 Mediante La Carta 5167 Xxxx Xxxx Xx01"
    " Presso Trattoria Da Nello Bologna"
)


@pytest.mark.parametrize(
    ("note", "details", "expected"),
    [
        # A card payment: the merchant, once, without card number, date and time.
        ("Trattoria Da Nello Bologna", CARD_DETAILS, "Trattoria Da Nello Bologna"),
        # A generic operation: what the details say it was for.
        ("Pagamento Effettuato Su Pos Estero", "Www.libreria-online.eu", "libreria-online.eu"),
        (
            "Addebito Diretto Sdd",
            "Addebito SDD Luce e Gas Felsina Fattura 2026/0000123",
            "Luce e Gas Felsina Fattura",
        ),
        (
            "Bonifico Da Voi Disposto",
            "Bonifico disposto a favore di PROPRIETARIO FAKE Affitto novembre via Saragozza",
            "PROPRIETARIO FAKE Affitto novembre via Saragozza",
        ),
        # No details: the operation itself.
        ("Stipendio O Pensione", None, "Stipendio O Pensione"),
        # A payment service in front of the merchant says nothing about what was bought.
        ("Sumup *Banco 12 Erbe", None, "Banco Erbe"),
        ("Paypal *Ticketone", None, "Ticketone"),
        (
            "Pagamento Satispay",
            "Satispay Europe Pagamento a Forno Bianchi",
            "Forno Bianchi",
        ),
    ],
)
def test_a_bank_line_is_searched_by_what_it_was_for(
    note: str, details: str | None, expected: str
) -> None:
    assert bank_search_text(note, details) == expected
