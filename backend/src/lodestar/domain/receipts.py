"""A receipt's printed words, turned into values by code (issue #140, design §6, ADR 0027).

The models only copy what is printed: the shop's name, the date as written, the total as written
and how it was paid. The total becomes an exact amount here (invariant 6), and must be one of
the amounts in the receipt's text, so a number the model made up never passes; the date is
resolved by `domain/dates.py` against the day the photo was sent, and never lies in the future.
"""

import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from lodestar.domain.dates import resolve_date

_CURRENCY = re.compile(r"€|\beur(?:o)?\b", re.IGNORECASE)
_PLAIN = re.compile(r"^\d+(?:[.,]\d{2})?$")  # 42 · 42,10 · 42.10
_GROUPED = re.compile(r"^\d{1,3}(?:\.\d{3})+(?:,\d{2})?$")  # 1.234 · 1.234,56
_IN_TEXT = re.compile(r"(?<![\d.,])(\d{1,3}(?:\.\d{3})+,\d{2}|\d+[.,]\d{2})(?![.,]?\d)")
_DATE = re.compile(r"\b(\d{1,2}[/.-]\d{1,2}[/.-](?:\d{4}|\d{2}))\b")
LEGAL_FORMS = frozenset({"srl", "srls", "spa", "snc", "sas", "sapa", "ss", "sc", "scarl"})


@dataclass(frozen=True)
class ReceiptImage:
    data: bytes
    mime: str  # image/jpeg · image/png · image/webp


def receipt_total(text: str | None) -> Decimal | None:
    """The total as printed ("42,10", "€ 1.234,56", "42.10") as an exact positive amount, or
    None when it isn't one (more than 2 decimals, zero, negative, words)."""
    if text is None:
        return None
    plain = _CURRENCY.sub("", text).replace(" ", "").strip()
    if _GROUPED.match(plain):
        plain = plain.replace(".", "")
    elif not _PLAIN.match(plain):
        return None
    value = Decimal(plain.replace(",", "."))
    return value.quantize(Decimal("0.01")) if value > 0 else None


def amounts_in(text: str) -> set[Decimal]:
    """Every amount with cents written in the receipt's text: what a total may be."""
    found = (receipt_total(m) for m in _IN_TEXT.findall(text))
    return {amount for amount in found if amount is not None}


def receipt_date(text: str | None, today: date) -> date | None:
    """The date printed on the receipt ("15/11/2026 11:20", "15-11-26"), seen from `today` (the
    day the photo was sent); None when there is none, it's impossible or it's in the future."""
    if text is None or (match := _DATE.search(text)) is None:
        return None
    day = resolve_date(match[1], today)
    return day if day is not None and day <= today else None


def _merchant_words(name: str) -> list[str]:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().casefold()
    plain = re.sub(r"[^a-z0-9 ]", " ", plain.replace(".", ""))
    return [word for word in plain.split() if word not in LEGAL_FORMS]


def same_merchant(read: str | None, expected: str) -> bool:
    """The same shop, ignoring case, accents, punctuation and the legal form (S.r.l., SNC…);
    one name may hold the other ("Stazione di servizio Rossi Carburanti" ~ "Rossi Carburanti")."""
    a, b = " ".join(_merchant_words(read or "")), " ".join(_merchant_words(expected))
    if not a or not b:
        return False
    return f" {a} " in f" {b} " or f" {b} " in f" {a} "


def _euro(amount: Decimal) -> str:
    """Italian format, as the user writes it: 1.234,50."""
    return f"{amount:,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".")


def receipt_message(
    merchant: str | None,
    day: date | None,
    total: Decimal,
    payment: str | None,
    caption: str | None,
    purpose: str | None = None,
) -> str:
    """A reading written as the message the user would send (#141), for the text parser to
    pick category, subcategory, account and tag as usual. The caption comes first: what the
    user writes ("contanti", "revolut", a tag) weighs more than what the receipt prints.
    `purpose`, what was bought or paid for, follows the merchant (#156): a shop's name alone
    rarely tells the category."""
    name = " ".join(p for p in (merchant, f"({purpose})" if purpose else None) if p)
    parts = [f"Scontrino {name}:" if name else "Scontrino:", _euro(total)]
    head = " ".join(parts)
    if day is not None:
        head += f" del {day:%d/%m/%Y}"
    if payment == "card":
        head += ", pagato con carta"
    elif payment == "cash":
        head += ", pagato in contanti"
    note = (caption or "").strip()
    return f"{note}. {head}" if note else head


def receipt_mismatch(
    amounts: list[Decimal], days: list[date], total: Decimal, day: date | None
) -> str | None:
    """Why the drafted lines don't match the receipt they come from, or None: their amounts
    must add up to its total, and their dates be its date when one was read."""
    problems = []
    drafted = sum(amounts, Decimal("0"))
    if drafted != total:
        problems.append(f"the lines add up to {_euro(drafted)}, the receipt says {_euro(total)}")
    if day is not None and any(d != day for d in days):
        problems.append(f"a line is not dated {day:%d/%m/%Y}, the receipt's date")
    return "; ".join(problems) or None
