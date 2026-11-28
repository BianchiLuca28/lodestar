from decimal import Decimal

import pytest

from lodestar.domain.money import written_amounts


@pytest.mark.parametrize(
    ("text", "amount"),
    [
        ("spesa alla coop 34,20", "34.20"),
        ("affitto novembre 1.234,50", "1234.50"),
        ("supermerkato esselunga 23.4", "23.40"),
        ("treno per modena 5,9", "5.90"),
        ("cena da Nino 48€", "48"),
        ("€6,50 aperitivo", "6.50"),
        ("arrivato lo stipendio 2150", "2150"),
        ("stipendio 2.150", "2150"),
        ("tfr 8408,59 il 22", "8408.59"),
    ],
)
def test_amounts_written_in_italian_formats_are_found(text: str, amount: str) -> None:
    assert Decimal(amount) in written_amounts(text)


def test_a_message_without_numbers_has_no_amounts() -> None:
    assert written_amounts("pizza con gli amici") == set()


def test_every_number_counts() -> None:
    assert written_amounts("mercato 12, caffè 1,20 e pane 2,50") >= {
        Decimal("12"),
        Decimal("1.20"),
        Decimal("2.50"),
    }
