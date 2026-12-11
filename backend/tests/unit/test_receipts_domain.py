"""What a receipt says, turned into values by code (issue #140): total, date, merchant."""

from datetime import date
from decimal import Decimal

import pytest

from lodestar.domain.receipts import (
    amounts_in,
    receipt_date,
    receipt_message,
    receipt_mismatch,
    receipt_total,
    same_merchant,
)
from lodestar.domain.review_notes import decode
from lodestar.domain.review_notes import note as review

TODAY = date(2026, 11, 20)


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("42,10", "42.10"),
        ("€ 42,10", "42.10"),
        ("1.234,56", "1234.56"),
        ("42.10", "42.10"),
        ("EUR 7", "7.00"),
    ],
)
def test_a_printed_total_is_an_exact_amount(text: str, value: str) -> None:
    assert receipt_total(text) == Decimal(value)


@pytest.mark.parametrize("text", ["", "0,00", "-3,50", "4,485", "dodici", None])
def test_a_total_that_is_not_a_positive_amount_in_cents_is_none(text: str | None) -> None:
    assert receipt_total(text) is None


def test_the_amounts_of_a_receipt_s_text_are_found_to_check_the_total() -> None:
    text = "MOZZARELLA 1,99\nTOTALE COMPLESSIVO 4,48\nPagamento elettronico 4,48\nN. 2158"
    assert amounts_in(text) == {Decimal("1.99"), Decimal("4.48")}


@pytest.mark.parametrize(
    ("text", "day"),
    [
        ("15/11/2026", date(2026, 11, 15)),
        ("15/11/2026 11:20", date(2026, 11, 15)),  # the time printed next to it
        ("15-11-26 09:40:12", date(2026, 11, 15)),
        ("15.11.2026 ore 21:30", date(2026, 11, 15)),
        ("28/10/26", date(2026, 10, 28)),
    ],
)
def test_a_printed_date_is_read_with_or_without_the_time(text: str, day: date) -> None:
    assert receipt_date(text, TODAY) == day


@pytest.mark.parametrize("text", ["21/11/2026", "31/02/2026", "ieri sera", "", None])
def test_a_future_impossible_or_unreadable_date_is_none(text: str | None) -> None:
    assert receipt_date(text, TODAY) is None


@pytest.mark.parametrize(
    ("printed", "expected", "same"),
    [
        ("SUPERMERCATO IL GIRASOLE S.R.L.", "Supermercato Il Girasole", True),
        ("Caffetteria Due Torri snc", "Caffetteria Due Torri", True),
        ("Stazione di servizio Rossi Carburanti", "Rossi Carburanti", True),  # one in the other
        ("Pizzeria Zi Nenè", "PIZZERIA ZI NENE", True),  # accents and case
        ("Bar Centrale", "Bar Stazione", False),
        ("", "Bar Centrale", False),
    ],
)
def test_merchants_are_compared_normalised(printed: str, expected: str, same: bool) -> None:
    assert same_merchant(printed, expected) is same


# From a reading to the parser's message, and the lines checked against it (#141)


def test_a_reading_is_written_as_a_message_the_parser_understands() -> None:
    text = receipt_message("Space-Smash", date(2026, 12, 5), Decimal("46.30"), "card", None)
    assert text == "Scontrino Space-Smash: 46,30 del 05/12/2026, pagato con carta"


def test_the_caption_comes_first_and_missing_fields_are_left_out() -> None:
    text = receipt_message(None, None, Decimal("1234.50"), "cash", "cena con Marco revolut")
    assert text == "cena con Marco revolut. Scontrino: 1.234,50, pagato in contanti"
    assert receipt_message("Bar", None, Decimal("2.80"), None, "  ") == "Scontrino Bar: 2,80"


def test_lines_that_add_up_to_the_receipt_on_its_day_pass() -> None:
    assert receipt_mismatch([Decimal("46.30")], [date(2026, 12, 5)], Decimal("46.30"),
                            date(2026, 12, 5)) is None  # fmt: skip
    split = [Decimal("30.00"), Decimal("16.30")]  # "metà Marco": still the receipt's total
    assert receipt_mismatch(split, [date(2026, 12, 5)] * 2, Decimal("46.30"), None) is None


def test_lines_off_the_receipt_s_total_or_day_are_flagged() -> None:
    note = receipt_mismatch([Decimal("40.00")], [date(2026, 12, 5)], Decimal("46.30"),
                            date(2026, 12, 5))  # fmt: skip
    assert decode(note) == [review("receipt_lines_total", drafted="40.00", total="46.30")]
    note = receipt_mismatch([Decimal("46.30")], [date(2026, 12, 6)], Decimal("46.30"),
                            date(2026, 12, 5))  # fmt: skip
    assert decode(note) == [review("receipt_lines_day", date="2026-12-05")]


def test_what_the_document_is_for_follows_the_merchant() -> None:
    text = receipt_message("Space-Smash", date(2026, 12, 5), Decimal("46.30"), "card", None,
                           "hamburger, birre")  # fmt: skip
    assert text == (
        "Scontrino Space-Smash (hamburger, birre): 46,30 del 05/12/2026, pagato con carta"
    )
    assert receipt_message(None, None, Decimal("9.00"), None, None, "focaccia") == (
        "Scontrino (focaccia): 9,00"
    )
