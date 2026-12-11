"""Why a draft needs a look before approval ("Da controllare", #209): a code and its values.

Code writes the reasons; the Inbox shows them through i18n (`inbox.review.<code>`) and the bot
in Italian (`jobs/telegram_drafts.py`). The parser's checks are also the feedback its model
gets on a retry: `english` gives that text, unchanged from before codes existed, so prompts
and evals stay comparable.

Stored in `drafts.review_note` as a JSON list. Drafts from before keep their English text and
read back as one `text` note per line.
"""

import json
from dataclasses import dataclass, field


@dataclass(frozen=True)
class ReviewNote:
    code: str
    # Values as plain strings: amounts "12.50", dates ISO, line numbers "1"
    params: dict[str, str] = field(default_factory=dict)


# Every code, with the values its text uses. A test keeps the Inbox and the bot in step.
CODES: dict[str, tuple[str, ...]] = {
    # the message parser (ai/graphs/parse_message.py)
    "no_lines": (),
    "amount_not_written": ("line", "amount"),
    "future_date": ("line", "date"),
    "invalid_line": ("line", "error"),  # error: an `error.*` key; detail: the English text
    "unreadable_date": ("line", "words", "date"),
    "model_answer": (),  # the model's answer could not be read; detail: why
    # document reading (ai/graphs/read_receipt.py, domain/receipts.py)
    "receipt_total": (),
    "receipt_date": (),
    "receipt_merchant": (),
    "receipt_merchant_missing": (),
    "receipt_due_date": ("words",),
    "receipt_lines_total": ("drafted", "total"),
    "receipt_lines_day": ("date",),
    # category suggestion for bank lines (jobs/suggest_categories.py)
    "category_not_suggested": (),
    "model_down": (),
    # broker statements (domain/securities.py)
    "coupon_not_in_calendar": (),
    # a note written before codes existed, shown as it is
    "text": ("text",),
}


def note(code: str, **params: object) -> ReviewNote:
    if code not in CODES:
        raise ValueError(f"unknown review note {code!r}")
    return ReviewNote(code, {k: str(v) for k, v in params.items()})


def english(n: ReviewNote) -> str:
    """The note in English: the parser's retry feedback and the logs. The parser's wording is
    kept word for word (it is part of what the model reads)."""
    p = n.params
    match n.code:
        case "no_lines":
            return "no lines: the message must produce at least one line"
        case "amount_not_written":
            return (
                f"line {p['line']}: amount {p['amount']} is not written in the message;"
                " use only the amounts the message gives"
            )
        case "future_date":
            return f"line {p['line']}: date {p['date']} is in the future (today is {p['today']})"
        case "invalid_line":
            return f"line {p['line']}: {p['detail']}"
        case "unreadable_date":
            return (
                f'line {p["line"]}: could not read the date "{p["words"]}";'
                f" set to {p['date']}, check it"
            )
        case "model_answer":
            return p["detail"]
        case "text":
            return p["text"]
    detail = p.get("detail")
    return f"{n.code}: {detail}" if detail else n.code


def encode(notes: list[ReviewNote]) -> str | None:
    """The stored form; None when there is nothing to check."""
    if not notes:
        return None
    return json.dumps([{"code": n.code, "params": n.params} for n in notes], ensure_ascii=False)


def decode(stored: str | None) -> list[ReviewNote]:
    """The notes of a stored review_note, old English text included."""
    if not stored:
        return []
    try:
        items = json.loads(stored)
    except ValueError:
        items = None
    if isinstance(items, list) and all(isinstance(i, dict) and "code" in i for i in items):
        return [ReviewNote(str(i["code"]), dict(i.get("params") or {})) for i in items]
    return [ReviewNote("text", {"text": line}) for line in stored.splitlines() if line.strip()]


def combine(*stored: str | None) -> str | None:
    """Several stored notes as one, in order."""
    return encode([n for s in stored for n in decode(s)])
