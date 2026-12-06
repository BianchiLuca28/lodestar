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
    due_date_text: str | None = None  # a bill's due date as printed (#157)


class ColumnGuess(BaseModel):
    """The model's guess at an unknown bank export's columns (#144): names copied from its
    header, checked in code; the user confirms or changes them."""

    date: str | None = None
    note: str | None = None
    amount: str | None = None
    money_in: str | None = None
    money_out: str | None = None
    details: str | None = None
    hint: str | None = None
    status: str | None = None
    skip: list[str] = []
    date_format: Literal["dmy", "mdy", "ymd"] = "dmy"
    decimal: Literal[",", "."] = ","
