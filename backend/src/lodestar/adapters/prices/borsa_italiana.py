"""Bond prices from Borsa Italiana's MOT page (design §10, issue #99), as the user's Sheet did.

The page shows one dated price, in % of nominal: the "Prezzo di riferimento" with its
"Data di riferimento", or else the "Prezzo ufficiale" with its date. It works for BTPs and
foreign government bonds alike (the URL redirects to the bond's `…-MOTX.html` page).

A page that can't be trusted never gives a price: another bond's ISIN, an unreadable number,
a price outside a bond's range, or a different layout (also what an antivirus block page
looks like) raise `LayoutChanged` with the reason, which the job logs.
"""

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser

import httpx

from lodestar.domain.prices import STEP

URL = "https://www.borsaitaliana.it/borsa/obbligazioni/mot/btp/scheda/{isin}.html?lang=it"
USER_AGENT = "Lodestar/0.3 (personal finance tracker; one daily bond price)"
TIMEOUT = 15.0  # seconds: one polite request a day per bond

ISIN_LABEL = "Codice Isin"
PRICES = (  # label of the price, label of its date: the first pair found wins
    ("Prezzo di riferimento", "Data di riferimento"),
    ("Prezzo ufficiale", "Data Pr Ufficiale"),
)
MAX_PRICE = Decimal(300)  # % of nominal: a government bond never trades near this
NUMBER = re.compile(r"^\d{1,3}(\.\d{3})*(,\d+)?$|^\d+([.,]\d+)?$")
DAY = re.compile(r"^(\d{2})/(\d{2})/(\d{2}|\d{4})$")


class LayoutChanged(ValueError):
    """The page isn't the one expected: no price is taken from it."""


class _Rows(HTMLParser):
    """Collects the text of each table cell, row by row."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[str]] = []
        self._cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "tr":
            self.rows.append([])
        elif tag == "td" and self.rows:
            self._cell = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "td" and self._cell is not None:
            self.rows[-1].append(" ".join("".join(self._cell).split()))
            self._cell = None

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)


# Removed before parsing: scripts and styles (their text may hold look-alike tables), and old
# Internet Explorer conditional comments, whose `<![endif]-->` makes Python's HTML parser
# swallow the rest of the page.
NOISE = re.compile(
    r"<script\b.*?</script\s*>|<style\b.*?</style\s*>"
    r"|<!--\[if[^\]]*\]>(?:<!-->)?|<!\[endif\]-->",
    re.IGNORECASE | re.DOTALL,
)


def _labelled(html: str) -> dict[str, str]:
    parser = _Rows()
    parser.feed(NOISE.sub("", html))
    return {row[0]: row[1] for row in parser.rows if len(row) == 2 and row[0]}


def parse_number(text: str) -> Decimal:
    """'97,45', '1.097,45' (Italian) or '97.45' (English)."""
    text = text.strip()
    if not NUMBER.match(text):
        raise LayoutChanged(f"unreadable number {text!r}")
    if "," in text:
        text = text.replace(".", "").replace(",", ".")
    try:
        return Decimal(text)
    except InvalidOperation as exc:
        raise LayoutChanged(f"unreadable number {text!r}") from exc


def _parse_day(text: str) -> date:
    match = DAY.match(text.strip())
    if not match:
        raise LayoutChanged(f"unreadable date {text!r}")
    year = int(match[3]) + (2000 if len(match[3]) == 2 else 0)
    try:
        return date(year, int(match[2]), int(match[1]))
    except ValueError as exc:
        raise LayoutChanged(f"unreadable date {text!r}") from exc


def parse_page(html: str, isin: str) -> tuple[date, Decimal]:
    """The page's dated price for `isin`, or LayoutChanged saying why not."""
    values = _labelled(html)
    page_isin = values.get(ISIN_LABEL)
    if page_isin is None:
        raise LayoutChanged("no ISIN in a labelled table: layout changed or page blocked")
    if page_isin != isin:
        raise LayoutChanged(f"the page is for {page_isin}, not {isin}")
    for price_label, day_label in PRICES:
        price_text, day_text = values.get(price_label), values.get(day_label)
        if price_text and day_text:
            price = parse_number(price_text)
            if not 0 < price < MAX_PRICE:
                raise LayoutChanged(f"price {price_text!r} out of a bond's range")
            return _parse_day(day_text), price.quantize(STEP)
    raise LayoutChanged("no reference nor official price: layout changed")


class BorsaItalianaProvider:
    """Implements `domain.ports.PriceProvider`; the symbol it is asked for is the ISIN."""

    def daily_closes(self, symbol: str, start: date, end: date) -> list[tuple[date, Decimal]]:
        response = httpx.get(
            URL.format(isin=symbol),
            headers={"User-Agent": USER_AGENT},
            timeout=TIMEOUT,
            follow_redirects=True,
        )
        response.raise_for_status()
        day, price = parse_page(response.text, symbol)
        return [(day, price)] if start <= day <= end else []
