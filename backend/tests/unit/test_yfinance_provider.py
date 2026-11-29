"""The yfinance adapter's conversion, on a local frame: no network (issue #98)."""

from datetime import date
from decimal import Decimal

import pandas as pd
import pytest

from lodestar.adapters.prices.yfinance import NotInEuro, closes_from


def frame(closes: list[float]) -> pd.DataFrame:
    index = pd.DatetimeIndex(
        ["2026-11-26", "2026-11-27", "2026-11-30"][: len(closes)], tz="Europe/Berlin"
    )
    return pd.DataFrame({"Close": closes}, index=index)


def test_closes_become_exact_dated_prices() -> None:
    assert closes_from(frame([141.1, 142.34561, 143.0]), "EUR") == [
        (date(2026, 11, 26), Decimal("141.1000")),
        (date(2026, 11, 27), Decimal("142.3456")),
        (date(2026, 11, 30), Decimal("143.0000")),
    ]


def test_missing_closes_are_skipped() -> None:
    assert closes_from(frame([141.1, float("nan")]), "EUR") == [
        (date(2026, 11, 26), Decimal("141.1000"))
    ]


def test_an_empty_answer_is_no_prices() -> None:
    assert closes_from(pd.DataFrame({"Close": []}), "EUR") == []


def test_a_quote_not_in_euro_is_refused() -> None:
    with pytest.raises(NotInEuro):
        closes_from(frame([100.0]), "USD")
