"""Output schemas the LLM must fill; validated in code after every call."""

import datetime as dt
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel


class ProposedLine(BaseModel):
    # The LLM copies the date words verbatim ("ieri", "giovedì", "il 2 novembre", or null);
    # `date` is then set by code (domain/dates.py). A date the model computes is ignored.
    date_text: str | None = None
    date: dt.date | None = None
    amount: Decimal
    from_account: str | None = None
    to_account: str | None = None
    category: str
    subcategory: str | None = None
    note: str | None = None
    tag: str | None = None


class Extraction(BaseModel):
    lines: list[ProposedLine]


class CategoryPick(BaseModel):
    """A suggested category for an imported bank line (#137); null when nothing fits."""

    category: str | None
    subcategory: str | None = None


class ReceiptReading(BaseModel):
    """What a receipt says (#140), copied from its OCR text: code turns it into values."""

    merchant: str | None = None
    date_text: str | None = None  # as printed: "15/11/26"; the date is resolved in code
    total: str | None = None  # as printed: "42,10"; checked against the amounts in the text
    payment: Literal["card", "cash"] | None = None  # only when the receipt says
    purpose: str | None = None  # what was bought or paid for, in a few words (#156)
