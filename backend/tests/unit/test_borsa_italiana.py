"""Borsa Italiana's MOT page, parsed from saved HTML: no network (issue #99)."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
import respx

from lodestar.adapters.prices.borsa_italiana import (
    URL,
    BorsaItalianaProvider,
    LayoutChanged,
    parse_number,
    parse_page,
)

PAGES = Path(__file__).parents[1] / "fixtures" / "prices"
ISIN = "IT0000000AB1"


def page(name: str) -> str:
    return (PAGES / name).read_text("utf-8")


GOOD = "borsa_italiana_good.html"


def test_the_last_trade_as_fineco_shows_it() -> None:
    # The header's "Ultimo Contratto: 27/11/26" dates the first row of the trades list;
    # on the same day it wins over the reference price (97,45).
    assert parse_page(page(GOOD), ISIN) == (date(2026, 11, 27), Decimal("97.5200"))


def test_a_newer_last_trade_wins_over_the_previous_days_reference_price() -> None:
    html = page(GOOD).replace("<strong>27/11/26&nbsp;", "<strong>30/11/26&nbsp;")
    assert parse_page(html, ISIN) == (date(2026, 11, 30), Decimal("97.5200"))


def test_without_trades_the_reference_price_with_its_date() -> None:
    html = page(GOOD).replace("17:24:09", "").replace("17:12:21", "")
    assert parse_page(html, ISIN) == (date(2026, 11, 27), Decimal("97.4500"))


def test_a_newer_reference_price_wins_over_old_trades() -> None:
    html = page(GOOD).replace("<strong>27/11/26&nbsp;", "<strong>20/11/26&nbsp;")
    assert parse_page(html, ISIN) == (date(2026, 11, 27), Decimal("97.4500"))


def test_without_a_reference_price_the_official_one() -> None:
    assert parse_page(page("borsa_italiana_official_only.html"), ISIN) == (
        date(2026, 11, 26),  # "26/11/26": a two-digit year
        Decimal("97.1234"),  # 97,12345 to 4 decimals
    )


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        ("borsa_italiana_other_isin.html", "IT0000000CD2"),  # another bond's page
        ("borsa_italiana_garbled.html", "n.d."),
        ("borsa_italiana_no_table.html", "layout"),
        ("blocked.html", "layout"),  # an antivirus page, not Borsa Italiana's
    ],
)
def test_a_page_that_cannot_be_trusted_gives_no_price(name: str, reason: str) -> None:
    with pytest.raises(LayoutChanged, match=reason):
        parse_page(page(name), ISIN)


@pytest.mark.parametrize(
    ("text", "value"),
    [("97,45", "97.45"), ("1.097,45", "1097.45"), ("97.45", "97.45"), ("98", "98")],
)
def test_italian_and_english_numbers(text: str, value: str) -> None:
    assert parse_number(text) == Decimal(value)


@pytest.mark.parametrize("text", ["", "n.d.", "97,4,5", "-"])
def test_unreadable_numbers(text: str) -> None:
    with pytest.raises(LayoutChanged):
        parse_number(text)


@pytest.mark.parametrize("price", ["0,00", "1234,56"])
def test_a_price_outside_a_bond_range_is_refused(price: str) -> None:
    html = page(GOOD).replace("97,52<", f"{price}<")
    with pytest.raises(LayoutChanged, match="range"):
        parse_page(html, ISIN)


@respx.mock
def test_the_provider_returns_the_price_when_it_is_in_the_window() -> None:
    route = respx.get(URL.format(isin=ISIN)).mock(
        return_value=httpx.Response(200, text=page(GOOD))
    )
    provider = BorsaItalianaProvider()
    assert provider.daily_closes(ISIN, date(2026, 11, 20), date(2026, 11, 30)) == [
        (date(2026, 11, 27), Decimal("97.5200"))
    ]
    assert provider.daily_closes(ISIN, date(2026, 11, 28), date(2026, 11, 30)) == []  # no newer
    assert "Lodestar" in route.calls[0].request.headers["User-Agent"]


@respx.mock
def test_an_http_error_raises() -> None:
    respx.get(URL.format(isin=ISIN)).mock(return_value=httpx.Response(503))
    with pytest.raises(httpx.HTTPStatusError):
        BorsaItalianaProvider().daily_closes(ISIN, date(2026, 11, 20), date(2026, 11, 30))
