from decimal import Decimal

import pytest

from lodestar.jobs.telegram_drafts import euro


@pytest.mark.parametrize(
    ("amount", "text"),
    [("30.5", "€ 30,50"), ("1234.56", "€ 1.234,56"), ("0.01", "€ 0,01"), ("8408.59", "€ 8.408,59")],
)
def test_amounts_are_shown_in_italian_format(amount: str, text: str) -> None:
    assert euro(Decimal(amount)) == text
