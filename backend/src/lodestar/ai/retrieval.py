"""What the few-shot search looks for: what was bought, not the amount, date or account (§6.1).

Embedding "benzina 20,13" whole matches notes that are numbers ("32.99") or full of dates
("Stipendio … ricevuto il 30 aprile"). Searching with "benzina" finds past fuel rows.
Account words say who paid, not what for: "colazione contanti" whole matches "Ricalcolo
finanze contanti" before past breakfasts, so they are left out too.
"""

import re
from collections.abc import Iterable

_WEEKDAY = r"(?:luned[iì]|marted[iì]|mercoled[iì]|gioved[iì]|venerd[iì]|sabato|domenica)"
_MONTH = (
    r"(?:gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|settembre|ottobre"
    r"|novembre|dicembre)"
)
_DATE_WORDS = [
    r"\b(?:\d+|un|uno|due|tre|quattro|cinque|sei) giorn[oi] fa\b",
    r"\bl['’]\s?altro\s?ieri\b|\baltroieri\b",
    r"\b(?:ieri|oggi|stamattina|stasera)(?: sera| mattina| pomeriggio)?\b",
    rf"\b{_WEEKDAY}(?: scors[oa])?\b",
    rf"\b(?:il |l['’]|del |dell['’])?\d{{1,2}}°? {_MONTH}(?: \d{{4}})?\b",
    r"\b(?:il |l['’]|del |dell['’])?\d{1,2}[/.-]\d{1,2}(?:[/.-]\d{2,4})?\b",
    r"\b(?:il |l['’]|del |dell['’])\d{1,2}°?(?=\s|$)",
    rf"\b{_MONTH}\b",
]
_CURRENCY = r"€|\beuro\b|\beur\b"
_DECIMAL = r"\b\d{1,3}(?:\.\d{3})*,\d{1,2}\b|\b\d+[.,]\d{1,2}\b|\b\d{1,3}(?:\.\d{3})+\b"
_AMOUNT_BEFORE_EURO = r"\b\d+\s*(?=€|\beuro\b)"
_CASH_WORDS = {"contanti", "cash"}
_PAID_WITH = r"(?:\b(?:con|in|da|dal|dalla|su|sul|sulla)\s+)?"  # "pagato con contanti"


def _account_words(accounts: Iterable[str]) -> list[str]:
    words = {w.lower() for name in accounts for w in re.findall(r"[^\W\d_]{3,}", name)}
    return sorted(words | _CASH_WORDS, key=len, reverse=True)


def search_text(message: str, accounts: Iterable[str] = ()) -> str:
    """The message without amounts, currency, date and account words; unchanged if empty after."""
    text = message
    for word in _account_words(accounts):
        pattern = rf"{_PAID_WITH}\b{re.escape(word)}\b"
        text = re.sub(pattern, " ", text, flags=re.IGNORECASE)
    for pattern in _DATE_WORDS:
        text = re.sub(pattern, " ", text, flags=re.IGNORECASE)
    text = re.sub(_DECIMAL, " ", text)  # before the next rule, or "1.234,50" loses only "50"
    text = re.sub(_AMOUNT_BEFORE_EURO, " ", text, flags=re.IGNORECASE)
    text = re.sub(_CURRENCY, " ", text, flags=re.IGNORECASE)
    text = re.sub(r"(?:\s\d+)+\s*$", " ", f" {text}")  # a trailing bare number is the amount
    text = re.sub(r"\s+", " ", text).strip()
    return text if re.search(r"[^\W\d_]", text) else message.strip()


# A bank's wording around what was bought (issue #137): card payment preambles, operation
# names and transfer phrases say nothing about the category, and numbers are card digits,
# times, dates and references.
_CARD_PREAMBLE = r"^effettuato il .*? presso\s+"
_BANK_PHRASES = (
    r"\baddebito(?: diretto)? sdd\b",
    r"\bpagamento effettuato su pos(?: estero)?\b",
    r"\bbonifico(?: istantaneo)?(?: eseguito)?(?: disposto)?(?: a favore di)?\b",
    r"\bwww\.",
    # Payment services in front of the merchant: "Sumup *Banco Erbe", "Satispay … a Forno".
    r"\b(?:sumup|paypal|sq|zettle_?)\s*\*",
    r"\bsatispay(?: europe)?(?: pagamento a)?\b",
)
_GENERIC_OPERATION = r"^(?:pagamento|bonifico|addebito|prelievo|accredito|commissioni)\b"


def _clean_bank_text(text: str) -> str:
    text = re.sub(_CARD_PREAMBLE, "", text.strip(), flags=re.IGNORECASE)
    text = re.sub(r"\S*\d\S*", " ", text)
    text = re.sub(r"\s+", " ", text)
    for pattern in _BANK_PHRASES:
        text = re.sub(pattern, " ", text, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", text).strip()


def bank_search_text(note: str, details: str | None) -> str:
    """What a bank line was for, to search the example index with: the merchant of a card
    payment, the details of a generic operation ("Pagamento … Pos", "Bonifico …"), or the
    operation with whatever the details add."""
    clean_note = _clean_bank_text(note) or note.strip()
    extra = _clean_bank_text(details or "")
    if re.match(_GENERIC_OPERATION, note.strip(), flags=re.IGNORECASE):
        return extra or clean_note
    if not extra or clean_note.lower() in extra.lower() or extra.lower() in clean_note.lower():
        return clean_note
    return f"{clean_note} {extra}"
