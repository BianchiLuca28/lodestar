"""When to fetch prices, which price wins, when one is stale (issue #98)."""

from datetime import date
from decimal import Decimal

import pytest

from lodestar.domain.errors import FieldError
from lodestar.domain.prices import (
    Attempt,
    attempt_due,
    fetch_from,
    is_stale,
    replaces,
    validate_manual_price,
)

TODAY = date(2026, 11, 30)  # a Monday


def test_without_prices_history_starts_at_the_first_trade() -> None:
    assert fetch_from(None, date(2026, 7, 29), TODAY) == date(2026, 7, 29)


def test_without_prices_nor_trades_the_last_30_days_are_enough() -> None:
    assert fetch_from(None, None, TODAY) == date(2026, 10, 31)


def test_a_price_from_yesterday_or_today_is_fresh_enough() -> None:
    assert fetch_from(date(2026, 11, 29), date(2026, 7, 29), TODAY) is None
    assert fetch_from(TODAY, None, TODAY) is None


def test_an_older_price_fetches_the_days_after_it() -> None:
    assert fetch_from(date(2026, 11, 27), date(2026, 7, 29), TODAY) == date(2026, 11, 28)


def test_stale_after_a_week() -> None:
    assert not is_stale(date(2026, 11, 23), TODAY)  # exactly 7 days
    assert is_stale(date(2026, 11, 22), TODAY)
    assert not is_stale(TODAY, TODAY)


def test_a_manual_price_beats_a_fetched_one_for_the_same_day() -> None:
    assert replaces("manual", "yfinance")  # the user corrects a fetched price
    assert replaces("manual", "manual")  # and their own
    assert replaces("yfinance", "yfinance")  # a refresh updates its own close
    assert not replaces("yfinance", "manual")  # never what the user typed


def test_a_manual_price_is_positive_and_not_in_the_future() -> None:
    assert validate_manual_price(Decimal("98.4512"), TODAY, TODAY) == Decimal("98.4512")
    with pytest.raises(FieldError) as exc:
        validate_manual_price(Decimal("0"), TODAY, TODAY)
    assert (exc.value.field, exc.value.key) == ("price", "error.invalidPrice")
    with pytest.raises(FieldError) as exc:
        validate_manual_price(Decimal("1.123456"), TODAY, TODAY)  # 4 decimals at most
    assert exc.value.field == "price"
    with pytest.raises(FieldError) as exc:
        validate_manual_price(Decimal("10"), date(2026, 12, 1), TODAY)
    assert (exc.value.field, exc.value.key) == ("date", "error.futureDate")


def test_one_attempt_a_day_at_most() -> None:
    assert attempt_due(None, TODAY)
    assert attempt_due(Attempt(date(2026, 11, 29), after_close=True), TODAY)
    assert not attempt_due(Attempt(TODAY, after_close=True), TODAY)


def test_one_more_attempt_after_the_close_when_the_first_came_before() -> None:
    morning = Attempt(TODAY, after_close=False)
    assert not attempt_due(morning, TODAY, after_close=False)  # once before the close
    assert attempt_due(morning, TODAY, after_close=True)  # and once after
    assert not attempt_due(Attempt(TODAY, after_close=True), TODAY, after_close=True)
