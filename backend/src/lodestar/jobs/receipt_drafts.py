"""A receipt photo → a `receipt` draft: one path for Telegram photos (#141) and Inbox uploads
(#142). The reader (#140, #156) reads it; its reading is written as the message the user would
send, caption first, and parsed like one; code flags lines off the receipt's total or day.
A photo whose total can't be read gives no draft (None): an amount is never guessed. A model
that doesn't answer raises to the caller."""

from datetime import datetime
from zoneinfo import ZoneInfo

from langchain_core.language_models import BaseChatModel

from lodestar.adapters.db.drafts_repo import DraftRepository, StoredDraft
from lodestar.ai.graphs.parse_message import ParseContext, Retriever, parse_message
from lodestar.ai.graphs.read_receipt import read_receipt
from lodestar.domain.receipts import ReceiptImage, receipt_message, receipt_mismatch

ROME = ZoneInfo("Europe/Rome")


def draft_receipt(
    vision: BaseChatModel,
    model: BaseChatModel,
    ctx: ParseContext,
    drafts: DraftRepository,
    photo_file: str,
    photo: bytes,
    sent_at: datetime,
    caption: str | None = None,
    retriever: Retriever | None = None,
    inbound_message_id: int | None = None,
) -> StoredDraft | None:
    """`sent_at`: when the photo was sent (Telegram) or taken (upload); dates resolve against it.
    `ctx` carries the trip tag active then."""
    image = ReceiptImage(photo, "image/jpeg")
    reading = read_receipt(vision, model, image, sent_at.astimezone(ROME).date())
    if reading.total is None:
        return None
    text = receipt_message(reading.merchant, reading.date, reading.total, reading.payment,
                           caption, reading.purpose)  # fmt: skip
    result = parse_message(model, ctx, text, sent_at, retriever)
    mismatch = receipt_mismatch(
        [line.amount for line in result.lines],
        [line.date for line in result.lines],
        reading.total,
        reading.date,
    )
    notes = [n for n in (result.review_note, reading.review_note, mismatch) if n]
    return drafts.create(
        result.lines,
        source="receipt",
        origin_text=text,
        review_note="; ".join(notes) or None,
        inbound_message_id=inbound_message_id,
        photo_file=photo_file,
        photo_text=reading.text or None,
    )
