from datetime import date

from lodestar.ai.evals.gen_private import (
    MONEY_BACK,
    Row,
    expense_categories,
    required_words,
    with_required_words,
)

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


def test_money_received_in_an_expense_category_needs_a_money_back_word() -> None:
    refund = Row(1, date(2026, 3, 28), 3099, None, DEFAULT, "🛍️ Shopping", None, "Cassetta", None)
    assert required_words(refund, ACCOUNTS, expense_categories={"🛍️ Shopping"}) == [MONEY_BACK]
    salary = Row(2, date(2026, 3, 31), 9900, None, DEFAULT, "💰 Stipendio", None, "Marzo", None)
    assert required_words(salary, ACCOUNTS, expense_categories={"🛍️ Shopping"}) == []


def test_mostly_expense_categories_come_from_the_ledger() -> None:
    def r(src: str | None, dst: str | None, cat: str) -> Row:
        return Row(1, date(2026, 3, 1), 100, src, dst, cat, None, "x", None)

    rows = [
        r(DEFAULT, None, "Shop"),
        r(DEFAULT, None, "Shop"),
        r(None, DEFAULT, "Shop"),
        r(None, DEFAULT, "Pay"),
        r(None, DEFAULT, "Pay"),
        r(DEFAULT, None, "Pay"),
    ]
    assert expense_categories(rows) == {"Shop"}
