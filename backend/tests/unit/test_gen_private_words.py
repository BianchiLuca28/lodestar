from datetime import date

from lodestar.ai.evals.gen_private import Row, required_words, with_required_words

DEFAULT, CASH = "Banca Aurora", "Contanti"
ACCOUNTS = [(DEFAULT, "bank"), (CASH, "cash"), ("Libretto Postale", "postal")]


def row(src: str | None, dst: str | None, note: str) -> Row:
    return Row(1, date(2026, 5, 1), 300, src, dst, "❓ Varie", None, note, None)


def test_the_default_account_needs_no_word() -> None:
    assert required_words(row(DEFAULT, None, "Pane"), ACCOUNTS) == []


def test_cash_needs_contanti_and_other_accounts_their_name() -> None:
    assert required_words(row(CASH, None, "Colazione"), ACCOUNTS) == [("contanti",)]
    assert required_words(row(DEFAULT, "Libretto Postale", "Risparmi"), ACCOUNTS) == [
        ("libretto", "postale")
    ]


def test_money_back_needs_a_money_back_word() -> None:
    [words] = required_words(row(None, DEFAULT, "Storno ciabatte"), ACCOUNTS)
    assert "storno" in words and "rimbors" in words


def test_a_return_trip_paid_is_not_money_back() -> None:
    assert required_words(row(DEFAULT, None, "Treno ritorno Monza"), ACCOUNTS) == []


def test_missing_words_are_added_and_present_ones_kept() -> None:
    groups = [("contanti",), ("storno", "rimbors")]
    assert with_required_words("ciabatte 66,40", groups) == "ciabatte 66,40 contanti storno"
    assert with_required_words("rimborsate ciabatte contanti 5", groups) == (
        "rimborsate ciabatte contanti 5"
    )


def test_an_amazon_row_needs_amazon() -> None:
    amazon = Row(1, date(2026, 5, 1), 300, DEFAULT, None, "📦 Amazon", None, "Oliera", None)
    assert required_words(amazon, ACCOUNTS) == [("amazon",)]
