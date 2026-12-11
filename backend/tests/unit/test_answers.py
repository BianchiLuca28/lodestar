"""Reading the plan interview's answers in code (#196): the model copies words, code reads them."""

from datetime import date
from decimal import Decimal as D

import pytest

from lodestar.domain.answers import (
    grounded,
    isin_country,
    parse_amount,
    parse_date,
    parse_int,
    parse_month_date,
    parse_percent,
)

TODAY = date(2026, 12, 11)


@pytest.mark.parametrize(
    ("text", "amount"),
    [("1.800", D(1800)), ("1800", D(1800)), ("1.800,50", D("1800.50")), ("€ 2.150", D(2150)),
     ("2150 euro", D(2150)), ("62,5", D("62.50")), ("22.000€", D(22000)), ("2 mila", D(2000)),
     ("1,5 mila", D(1500)), ("2k", D(2000)), ("0", D(0)), ("12.5", D("12.50"))],
)  # fmt: skip
def test_amounts_in_the_ways_people_write_them(text: str, amount: D) -> None:
    assert parse_amount(text) == amount


@pytest.mark.parametrize("text", ["", "tanti", "1.800 o 2.000", "1,800", "-50", "1.80.0"])
def test_unclear_amounts_are_none(text: str) -> None:
    assert parse_amount(text) is None


@pytest.mark.parametrize(("text", "n"), [("13", 13), ("tredici", 13), ("il 27", 27),
                                         ("quattordici mensilità", 14), ("3°", 3)])  # fmt: skip
def test_whole_numbers(text: str, n: int) -> None:
    assert parse_int(text) == n


def test_two_numbers_or_none_is_no_whole_number() -> None:
    assert parse_int("12 o 13") is None and parse_int("boh") is None and parse_int("2,5") is None


@pytest.mark.parametrize(("text", "rate"), [("30%", D("0.3")), ("30 per cento", D("0.3")),
                                            ("25", D("0.25")), ("0,3", D("0.3"))])  # fmt: skip
def test_percentages(text: str, rate: D) -> None:
    assert parse_percent(text) == rate


def test_a_percentage_above_100_is_none() -> None:
    assert parse_percent("130%") is None and parse_percent("0%") is None


@pytest.mark.parametrize(
    ("text", "day"),
    [("giugno 2031", date(2031, 6, 30)), ("fine giugno 2031", date(2031, 6, 30)),
     ("06/2031", date(2031, 6, 30)), ("2/2028", date(2028, 2, 29)),
     ("30/06/2031", date(2031, 6, 30)), ("15 marzo 2030", date(2030, 3, 15)),
     ("2031-06-30", date(2031, 6, 30)), ("Giugno del 2031", date(2031, 6, 30))],
)  # fmt: skip
def test_a_future_month_or_day(text: str, day: date) -> None:
    assert parse_month_date(text, TODAY) == day


def test_a_date_inside_a_sentence_is_found_when_there_is_only_one() -> None:
    assert parse_month_date("penso verso giugno del 2031", TODAY) == date(2031, 6, 30)
    assert parse_date("scade il 15/05/2030, credo") == date(2030, 5, 15)
    assert parse_month_date("giugno 2031 o luglio 2032", TODAY) is None


@pytest.mark.parametrize("text", ["2031", "metà 2031", "giugno", "giugno 2020", "tra 5 anni"])
def test_a_future_date_that_isnt_clear_or_isnt_future_is_none(text: str) -> None:
    assert parse_month_date(text, TODAY) is None


def test_a_maturity_needs_the_day() -> None:
    assert parse_date("01/06/2031") == date(2031, 6, 1)
    assert parse_date("1 giugno 2031") == date(2031, 6, 1)
    assert parse_date("giugno 2031") is None and parse_date("31/02/2031") is None


def test_the_country_comes_from_the_isin_and_only_the_templates_countries_count() -> None:
    assert isin_country("it0005436693") == "IT"
    assert isin_country("DE0001102549") == "DE"
    assert isin_country("US912828XG55") is None  # not a country the template allows
    assert isin_country("IT00054") is None


def test_grounded_means_the_words_are_in_the_answer() -> None:
    answer = "Direi 1.800, e la banca è  Banca  Nuova"
    assert grounded("1.800", answer) and grounded("banca nuova", answer)
    assert not grounded("2.000", answer) and not grounded("", answer)
