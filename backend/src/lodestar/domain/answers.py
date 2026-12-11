"""The plan interview's answers read in code (#196, invariant 2).

The model only copies the user's words for each value; these functions turn them into amounts,
numbers, rates and dates. Anything they cannot read with certainty is None, so the interview
asks again instead of guessing.
"""

import calendar
import re
import unicodedata
from datetime import date
from decimal import Decimal, InvalidOperation

from lodestar.domain.dates import MONTHS
from lodestar.domain.money import quantize

COUNTRIES = ("IT", "DE", "FR", "ES")  # the government bonds the plan's template allows

_WORDS = ("uno due tre quattro cinque sei sette otto nove dieci undici dodici tredici quattordici"
          " quindici sedici diciassette diciotto diciannove venti ventuno ventidue ventitre"
          " ventiquattro venticinque ventisei ventisette ventotto ventinove trenta"
          " trentuno")  # fmt: skip
NUMBER_WORDS = {word: n for n, word in enumerate(_WORDS.split(), start=1)}

_NUMBER = re.compile(r"(?<![\w.,])(\d+(?:[.,]\d+)*)(?:\s*(k|mila)\b)?(?![\d.,]*\d)", re.I)
_ISIN = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
_FILLER = {"fine", "di", "del", "dell", "entro", "a", "il", "nel", "per", "verso"}


def _plain(text: str) -> str:
    """Lower case, no accents, single spaces."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return " ".join("".join(c for c in decomposed if not unicodedata.combining(c)).split())


def grounded(words: str, answer: str) -> bool:
    """Whether `words` were really written in `answer` (case and spacing aside)."""
    return bool(words.strip()) and _plain(words) in _plain(answer)


def _number(token: str) -> Decimal | None:
    """ "1.800", "1.800,50", "62,5", "12.5", "1,800.50"; None when it can be read two ways."""
    try:
        if "," in token and "." in token:
            italian = token.rfind(",") > token.rfind(".")
            whole, _, decimals = token.rpartition("," if italian else ".")
            groups = whole.split("." if italian else ",")
            if any(len(g) != 3 for g in groups[1:]):
                return None
            return Decimal(f"{''.join(groups)}.{decimals}")
        if "," in token:
            whole, _, decimals = token.partition(",")
            if "," in decimals or len(decimals) == 3:  # "1,800": a thousand or 1.8?
                return None
            return Decimal(f"{whole}.{decimals}")
        groups = token.split(".")
        if len(groups) > 1 and all(len(g) == 3 for g in groups[1:]):
            return Decimal("".join(groups))  # "2.150": dots group thousands
        if len(groups) == 2:
            return Decimal(token)  # "12.5"
        return Decimal(token) if len(groups) == 1 else None
    except InvalidOperation:
        return None


def parse_amount(text: str) -> Decimal | None:
    """One amount in euros, written as people write it; None for none, two, or a negative."""
    if "-" in text:
        return None
    found = _NUMBER.findall(text)
    if len(found) != 1:
        return None
    token, thousands = found[0]
    value = _number(token)
    if value is None:
        return None
    return quantize(value * 1000 if thousands else value)


def parse_int(text: str) -> int | None:
    """One whole number, in digits ("27", "3°") or in Italian words ("tredici")."""
    digits = re.findall(r"\d+(?:[.,]\d+)?", text)
    words = [NUMBER_WORDS[w] for w in re.findall(r"[a-z]+", _plain(text)) if w in NUMBER_WORDS]
    if len(digits) + len(words) != 1:
        return None
    if words:
        return words[0]
    return int(digits[0]) if digits[0].isdigit() else None


def parse_percent(text: str) -> Decimal | None:
    """A rate as a fraction: "30%", "30 per cento", "25" and "0,3" are all read; (0, 1] only."""
    found = re.findall(r"\d+(?:[.,]\d+)?", text)
    if len(found) != 1:
        return None
    value = Decimal(found[0].replace(",", "."))
    if "%" in text or "per cento" in _plain(text) or value > 1:
        value = value / 100
    return value.normalize() if 0 < value <= 1 else None


def _month(word: str) -> int | None:
    return MONTHS.index(word) + 1 if word in MONTHS else None


def _day(year: int, month: int, day: int | None) -> date | None:
    if not 1 <= month <= 12:
        return None
    last = calendar.monthrange(year, month)[1]
    if day is None:
        return date(year, month, last)
    return date(year, month, day) if 1 <= day <= last else None


_MONTH_WORDS = "|".join(MONTHS)
_DATES = (  # a date inside a sentence: one of these, and only one, must appear
    r"\d{4}-\d{1,2}-\d{1,2}",
    r"\d{1,2}[/.]\d{1,2}[/.]\d{4}",
    rf"\d{{1,2}} (?:{_MONTH_WORDS}) \d{{4}}",
    r"(?<![/.\d])\d{1,2}[/.]\d{4}",
    rf"(?<!\d )(?:{_MONTH_WORDS}) \d{{4}}",
)


def _read(text: str, needs_day: bool) -> date | None:
    words = [w for w in re.split(r"[\s']+", _plain(text)) if w and w not in _FILLER]
    cleaned = " ".join(words)
    found = _exact(cleaned, needs_day)
    if found is not None:
        return found
    spans = [m for pattern in _DATES for m in re.finditer(pattern, cleaned)]
    readings = {d for m in spans if (d := _exact(m.group(0), needs_day)) is not None}
    return readings.pop() if len(readings) == 1 else None


def _exact(cleaned: str, needs_day: bool) -> date | None:
    if m := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", cleaned):
        return _day(int(m[1]), int(m[2]), int(m[3]))
    if m := re.fullmatch(r"(\d{1,2})[/.](\d{1,2})[/.](\d{4})", cleaned):
        return _day(int(m[3]), int(m[2]), int(m[1]))
    if m := re.fullmatch(r"(\d{1,2}) ([a-z]+) (\d{4})", cleaned):
        month = _month(m[2])
        return _day(int(m[3]), month, int(m[1])) if month else None
    if needs_day:
        return None
    if m := re.fullmatch(r"(\d{1,2})[/.](\d{4})", cleaned):
        return _day(int(m[2]), int(m[1]), None)
    if m := re.fullmatch(r"([a-z]+) (\d{4})", cleaned):
        month = _month(m[1])
        return _day(int(m[2]), month, None) if month else None
    return None


def parse_month_date(text: str, today: date) -> date | None:
    """A future date; a month without a day is its last day ("giugno 2031" is 30/06/2031)."""
    found = _read(text, needs_day=False)
    return found if found is not None and found > today else None


def parse_date(text: str) -> date | None:
    """A full date with its day, such as a bond's maturity."""
    return _read(text, needs_day=True)


def isin_country(isin: str) -> str | None:
    """The country of a government bond's ISIN, when it is one the template allows."""
    code = isin.strip().upper()
    if not _ISIN.match(code):
        return None
    return code[:2] if code[:2] in COUNTRIES else None
