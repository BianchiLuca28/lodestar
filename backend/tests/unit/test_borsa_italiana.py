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


def test_the_reference_price_with_its_date() -> None:
    assert parse_page(page("borsa_italiana_good.html"), ISIN) == (
        date(2026, 11, 27),
        Decimal("97.4500"),
    )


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
    html = page("borsa_italiana_good.html").replace(">97,45<", f">{price}<")
    with pytest.raises(LayoutChanged, match="range"):
        parse_page(html, ISIN)


@respx.mock
def test_the_provider_returns_the_price_when_it_is_in_the_window() -> None:
    route = respx.get(URL.format(isin=ISIN)).mock(
        return_value=httpx.Response(200, text=page("borsa_italiana_good.html"))
    )
    provider = BorsaItalianaProvider()
    assert provider.daily_closes(ISIN, date(2026, 11, 20), date(2026, 11, 30)) == [
        (date(2026, 11, 27), Decimal("97.4500"))
    ]
    assert provider.daily_closes(ISIN, date(2026, 11, 28), date(2026, 11, 30)) == []  # no newer
    assert "Lodestar" in route.calls[0].request.headers["User-Agent"]


@respx.mock
def test_an_http_error_raises() -> None:
    respx.get(URL.format(isin=ISIN)).mock(return_value=httpx.Response(503))
    with pytest.raises(httpx.HTTPStatusError):
        BorsaItalianaProvider().daily_closes(ISIN, date(2026, 11, 20), date(2026, 11, 30))
