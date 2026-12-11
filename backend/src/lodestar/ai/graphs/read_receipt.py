"""A receipt photo → its merchant, date, total, payment and purpose (#140, #156, ADR 0027, 0028).

ocr → extract → validate → (retry once) → finish.
Two models, one at a time: the OCR model (`models.vision`, GLM-OCR by default) transcribes the
photo into text; the parse model (`models.parse`) copies the fields from that text into
`ReceiptReading`. Code turns them into values (`domain/receipts.py`): the total must be one of the
amounts printed, the date is resolved against the day the photo was sent. A field still invalid
after the retry stays empty with a review note, never guessed (invariants 1 and 2). A model that
does not answer raises to the caller.
"""

import base64
import json
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Literal, TypedDict

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from lodestar.adapters.images import for_ocr
from lodestar.ai.schemas import ReceiptReading
from lodestar.domain.receipts import (
    Document,
    ReceiptImage,
    amounts_in,
    customer_names,
    document_day,
    receipt_total,
    same_merchant,
)
from lodestar.domain.review_notes import encode, note

__all__ = ["Document", "ReceiptImage", "ReceiptResult", "read_receipt"]

PROMPT_PATH = Path(__file__).parents[1] / "prompts" / "read_receipt.md"
OCR_PROMPT = "Text Recognition:"  # GLM-OCR's plain transcription task
MAX_ATTEMPTS = 2
MAX_PURPOSE = 80  # characters: a few words, never the whole item list


def _prompt() -> tuple[str, str]:
    first, _, body = PROMPT_PATH.read_text(encoding="utf-8").partition("\n")
    return first.removeprefix("version:").strip(), body.strip()


PROMPT_VERSION, PROMPT = _prompt()


@dataclass(frozen=True)
class ReceiptResult:
    merchant: str | None
    date: date | None
    total: Decimal | None
    payment: Literal["card", "cash"] | None  # None when the receipt doesn't say
    text: str  # what the OCR model read
    review_note: str | None
    attempts: int  # parse-model calls
    purpose: str | None = None  # what was bought or paid for, in a few words (#156)
    prompt_version: str = field(default=PROMPT_VERSION)


class State(TypedDict, total=False):
    text: str
    messages: list[BaseMessage]
    reading: ReceiptReading | None
    errors: list[str]
    attempts: int


def ocr_message(image: ReceiptImage) -> HumanMessage:
    url = f"data:{image.mime};base64,{base64.b64encode(image.data).decode()}"
    return HumanMessage(
        content=[
            {"type": "text", "text": OCR_PROMPT},
            {"type": "image_url", "image_url": {"url": url}},
        ]
    )


def _parse_answer(content: str) -> ReceiptReading:
    text = content.strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("the answer is not JSON")
    return ReceiptReading.model_validate(json.loads(text[start : end + 1]))


def _problems(reading: ReceiptReading, text: str, sent_on: date) -> list[str]:
    errors = []
    total = receipt_total(reading.total)
    if reading.total is None:
        errors.append("total: none found; copy it from the TOTALE line")
    elif total is None:
        errors.append(f"total: {reading.total!r} is not an amount in euros and cents")
    elif total not in amounts_in(text):
        errors.append(f"total: {reading.total!r} is not one of the amounts printed")
    if document_day(reading.date_text, reading.due_date_text, sent_on)[0] is None:
        if reading.date_text is None:
            errors.append("date: none found; copy the date printed on the document")
        else:
            errors.append(f"date: {reading.date_text!r} is not a readable date before {sent_on}")
    customers = customer_names(text)
    if reading.merchant and any(same_merchant(reading.merchant, c) for c in customers):
        errors.append(
            f"merchant: {reading.merchant!r} is the customer the document is addressed to, not"
            " who issued it; copy the issuer's name, usually at the top"
        )
    return errors


def _transcribe(vision: BaseChatModel, document: Document) -> str:
    """A PDF's own text as it is; otherwise each page through the OCR model, joined (#157)."""
    if document.text is not None:
        return document.text.strip()
    # A phone photo is shrunk first: GLM-OCR reads only the top of a full-size one.
    texts = (str(vision.invoke([ocr_message(for_ocr(page))]).content).strip()
             for page in document.pages)  # fmt: skip
    return "\n\n".join(t for t in texts if t)


def build_graph(  # type: ignore[no-untyped-def]
    vision: BaseChatModel, model: BaseChatModel, document: Document, sent_on: date
):
    def ocr(state: State) -> State:
        text = _transcribe(vision, document)
        messages: list[BaseMessage] = [
            SystemMessage(content=PROMPT),
            HumanMessage(content=f"Receipt text:\n{text}"),
        ]
        return {"text": text, "messages": messages, "attempts": 0}

    def extract(state: State) -> State:
        reply = model.invoke(state["messages"])
        content = str(reply.content)
        messages = [*state["messages"], AIMessage(content=content)]
        attempts = state["attempts"] + 1
        try:
            reading = _parse_answer(content)
        except (ValueError, ValidationError) as exc:
            return {"messages": messages, "reading": None, "errors": [f"invalid JSON: {exc}"],
                    "attempts": attempts}  # fmt: skip
        return {"messages": messages, "reading": reading, "errors": [], "attempts": attempts}

    def validate(state: State) -> State:
        reading = state.get("reading")
        if reading is None:
            return {}  # bad JSON keeps its error
        return {"errors": _problems(reading, state["text"], sent_on)}

    def retry(state: State) -> State:
        feedback = "Your answer has these problems:\n" + "\n".join(
            f"- {e}" for e in state["errors"]
        )
        feedback += "\nAnswer again with the corrected JSON only."
        return {"messages": [*state["messages"], HumanMessage(content=feedback)]}

    def after_ocr(state: State) -> str:
        return "extract" if state["text"] else END

    def route(state: State) -> str:
        if not state["errors"] or state["attempts"] >= MAX_ATTEMPTS:
            return END
        return "retry"

    graph = StateGraph(State)
    graph.add_node("ocr", ocr)
    graph.add_node("extract", extract)
    graph.add_node("validate", validate)
    graph.add_node("retry", retry)
    graph.add_edge(START, "ocr")
    graph.add_conditional_edges("ocr", after_ocr, {"extract": "extract", END: END})
    graph.add_edge("extract", "validate")
    graph.add_conditional_edges("validate", route, {"retry": "retry", END: END})
    graph.add_edge("retry", "extract")
    return graph.compile()


def read_receipt(
    vision: BaseChatModel,
    model: BaseChatModel,
    document: Document | ReceiptImage,
    sent_on: date,
) -> ReceiptResult:
    """What the receipt, invoice or bill in `document` (a photo, or a PDF's text or pages) says;
    `sent_on`: the day it was sent (Europe/Rome)."""
    if isinstance(document, ReceiptImage):
        document = Document((document,))
    final = build_graph(vision, model, document, sent_on).invoke({})
    text, attempts = final.get("text", ""), final.get("attempts", 0)
    if not text:
        unread = encode([note("receipt_total", detail="no text read from the photo")])
        return ReceiptResult(None, None, None, None, "", unread, 0)
    reading, errors = final.get("reading"), final.get("errors", [])
    if reading is None:
        unread = encode([note("receipt_total", detail="receipt not read: " + "; ".join(errors))])
        return ReceiptResult(None, None, None, None, text, unread, attempts)
    failed = {e.split(":", 1)[0] for e in errors}
    total = None if "total" in failed else receipt_total(reading.total)
    day, due_note = document_day(reading.date_text, reading.due_date_text, sent_on)
    merchant = None if "merchant" in failed else reading.merchant or None
    # What the user should check, one note per field the model's retries did not fix (#209)
    notes = [note(f"receipt_{field}", detail=e) for e in errors
             if (field := e.split(":", 1)[0]) in ("total", "date", "merchant")]  # fmt: skip
    if due_note:
        notes.append(note("receipt_due_date", words=reading.due_date_text, detail=due_note))
    if not reading.merchant:
        notes.append(note("receipt_merchant_missing"))
    partly = encode(notes)
    purpose = " ".join((reading.purpose or "").split())[:MAX_PURPOSE] or None
    return ReceiptResult(merchant, None if "date" in failed else day, total, reading.payment,
                         text, partly, attempts, purpose)  # fmt: skip
