"""What a receipt says, turned into values by code (issue #140): total, date, merchant."""

from datetime import date
from decimal import Decimal

import pytest

from lodestar.domain.receipts import (
    amounts_in,
    receipt_date,
    receipt_total,
    same_merchant,
)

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
