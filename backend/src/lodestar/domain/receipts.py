"""A receipt's printed words, turned into values by code (issue #140, design §6, ADR 0027).

The models only copy what is printed: the shop's name, the date as written, the total as written
and how it was paid. The total becomes an exact amount here (invariant 6), and must be one of
the amounts in the receipt's text, so a number the model made up never passes; the date is
resolved by `domain/dates.py` against the day the photo was sent, and never lies in the future.
"""

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from lodestar.domain.dates import resolve_date
from lodestar.domain.review_notes import encode, note

_CURRENCY = re.compile(r"€|\beur(?:o)?\b", re.IGNORECASE)
_PLAIN = re.compile(r"^\d+(?:[.,]\d{2})?$")  # 42 · 42,10 · 42.10
_GROUPED = re.compile(r"^\d{1,3}(?:\.\d{3})+(?:,\d{2})?$")  # 1.234 · 1.234,56
_IN_TEXT = re.compile(r"(?<![\d.,])(\d{1,3}(?:\.\d{3})+,\d{2}|\d+[.,]\d{2})(?![.,]?\d)")
_DATE = re.compile(r"\b(\d{1,2}[/.-]\d{1,2}[/.-](?:\d{4}|\d{2}))\b")
_CUSTOMER = re.compile(
    r"^[ \t]*(?:intestatario|intestato a|cliente|destinatario|contraente|spett\.?\s*le)\b"
    r"[ \t]*[:.]?[ \t]*(.*)$",
    re.IGNORECASE | re.MULTILINE,
)
_NAME_WORD = re.compile(r"[^\W\d_]{3,}")  # a word of letters: "n. 88231" names nobody
DUE_HORIZON = timedelta(days=60)  # a bill arrives weeks before its due date, not months
LEGAL_FORMS = frozenset({"srl", "srls", "spa", "snc", "sas", "sapa", "ss", "sc", "scarl"})


@dataclass(frozen=True)
class ReceiptImage:
    data: bytes
    mime: str  # image/jpeg · image/png · image/webp


@dataclass(frozen=True)
class Document:
    """What is read: a photo, or a PDF's pages (#157). `text`: a PDF's own text when it has one,
    read as it is instead of through the OCR model."""

    pages: tuple[ReceiptImage, ...]
    text: str | None = None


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


def receipt_date(text: str | None, today: date, latest: date | None = None) -> date | None:
    """The date printed on the receipt ("15/11/2026 11:20", "15-11-26"), seen from `today` (the
    day the photo was sent); None when there is none, it's impossible or it lies after `latest`
    (by default `today`: only a bill's due date may lie ahead)."""
    if text is None or (match := _DATE.search(text)) is None:
        return None
    day = resolve_date(match[1], today)
    return day if day is not None and day <= (latest or today) else None


def document_day(
    date_text: str | None, due_text: str | None, today: date
) -> tuple[date | None, str | None]:
    """The day a document is recorded on (#157, the user's decision of 06/12/2026): a bill's due
    date, when the money leaves the account, even if still ahead (up to DUE_HORIZON), so a later
    bank import finds it already recorded; otherwise the date printed. With a note when a due
    date was printed but not used."""
    issued = receipt_date(date_text, today)
    if due_text is None:
        return issued, None
    due = receipt_date(due_text, today, latest=today + DUE_HORIZON)
    if due is not None:
        return due, None
    if receipt_date(due_text, today, latest=date.max) is not None:
        why = f"more than {DUE_HORIZON.days} days ahead"
    else:
        why = "not readable"
    return issued, f"due date {due_text!r} {why}: the issue date is used"


def customer_names(text: str) -> list[str]:
    """Who a document is addressed to ("Intestatario: Mario Rossi", "Cliente" then the name on
    the next line, "Spett.le …"): the user, never the issuer (#157)."""
    lines = text.splitlines()
    names = []
    for match in _CUSTOMER.finditer(text):
        name = match[1].strip()
        if not name:  # the label alone: the name is on the next line with text
            at = text.count("\n", 0, match.start())
            name = next((line.strip() for line in lines[at + 1 :] if line.strip()), "")
        if _NAME_WORD.search(name):
            names.append(name)
    return names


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
        problems.append(note("receipt_lines_total", drafted=drafted, total=total))
    if day is not None and any(d != day for d in days):
        problems.append(note("receipt_lines_day", date=day))
    return encode(problems)
