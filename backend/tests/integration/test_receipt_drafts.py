"""A receipt photo from Telegram becomes a draft (issue #141): the reader of #140 reads it, the
text parser picks category, account and tag. Scripted fake models: the OCR model's text, then
the parse model's answers in order (the receipt's fields, then the lines)."""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from lodestar.adapters.db.drafts_repo import DraftRepository
from lodestar.adapters.db.inbound_repo import InboundRepository
from lodestar.adapters.receipt_store import ReceiptStore
from lodestar.adapters.telegram import parse_update
from lodestar.ai.graphs.parse_message import ParseContext
from lodestar.config.loader import load_config
from lodestar.domain.review_notes import decode, note
from lodestar.jobs.parse_inbound import NO_VISION, UNREADABLE, Receipts, parse_pending

EXAMPLE = Path(__file__).parents[3] / "config.example"
SENT = 1796505600  # 2026-12-06 00:00 UTC
OCR = """SPACE-SMASH DI ERCOLI & FRONTINI SNC
Coperto 3,00
TOTALE COMPLESSIVO 46,30
Pagamento elettronico 46,30
05-12-2026 23:15"""
FIELDS = {"merchant": "Space-Smash di Ercoli & Frontini", "date_text": "05-12-2026",
          "total": "46,30", "payment": "card", "purpose": "pizza, birre"}  # fmt: skip


def lines(**change: Any) -> str:
    line = {
        "date_text": "05/12/2026",
        "amount": "46.30",
        "from_account": "Banca Aurora",
        "to_account": None,
        "category": "🍝 Ristoranti",
        "subcategory": "Pizzeria",
        "note": "Space-Smash",
        "tag": None,
    }
    return json.dumps({"lines": [line | change]})


def fake(*answers: object) -> GenericFakeChatModel:
    texts = [a if isinstance(a, str) else json.dumps(a) for a in answers]
    return GenericFakeChatModel(messages=iter([AIMessage(content=t) for t in texts]))


class Down(GenericFakeChatModel):
    def invoke(self, *args: Any, **kwargs: Any) -> Any:
        raise ConnectionError("ollama is off")


@pytest.fixture
def ctx() -> ParseContext:
    return ParseContext.from_config(load_config(EXAMPLE))


@pytest.fixture
def store(app: FastAPI) -> ReceiptStore:
    store: ReceiptStore = app.state.photos  # data/receipts/, where the poller keeps photos
    return store


def photo(app: FastAPI, store: ReceiptStore, caption: str | None = None) -> InboundRepository:
    import io

    from PIL import Image

    message: dict[str, Any] = {"message_id": 9, "from": {"id": 42}, "chat": {"id": 42},
                               "date": SENT, "photo": [{"file_id": "f"}]}  # fmt: skip
    if caption:
        message["caption"] = caption
    raw = {"update_id": 9, "message": message}
    out = io.BytesIO()
    Image.new("RGB", (300, 500), "white").save(out, "JPEG")
    name = store.save("9", out.getvalue())
    inbound = InboundRepository(app.state.engine)
    parsed = parse_update(raw)
    assert parsed is not None
    inbound.add(parsed, raw, parsed.sent_at, name)
    return inbound


def run(
    app: FastAPI,
    ctx: ParseContext,
    inbound: InboundRepository,
    store: ReceiptStore,
    vision: GenericFakeChatModel | None,
    model: GenericFakeChatModel,
    trip: str | None = None,
) -> list[tuple[int, str]]:
    said: list[tuple[int, str]] = []
    parse_pending(
        model,
        ctx,
        inbound,
        DraftRepository(app.state.engine),
        trip_tag_at=lambda _: trip,
        receipts=Receipts(vision, store, lambda chat, text: said.append((chat, text))),
    )
    return said


def drafts(app: FastAPI) -> list[Any]:
    return DraftRepository(app.state.engine).by_status("pending")


def test_a_receipt_photo_becomes_a_receipt_draft(
    app: FastAPI, ctx: ParseContext, store: ReceiptStore
) -> None:
    inbound = photo(app, store)
    said = run(app, ctx, inbound, store, fake(OCR), fake(FIELDS, lines()))
    assert said == []
    [draft] = drafts(app)
    assert draft.draft.source == "receipt"
    assert draft.draft.origin_text == (
        "Scontrino Space-Smash di Ercoli & Frontini (pizza, birre): 46,30 del 05/12/2026, "
        "pagato con carta"
    )
    [line] = draft.lines
    assert (line.amount, line.date, line.category) == (
        Decimal("46.30"),
        date(2026, 12, 5),
        "🍝 Ristoranti",
    )
    assert draft.draft.review_note is None
    assert inbound.pending() == []


def test_the_caption_is_part_of_the_message_and_the_trip_tag_applies(
    app: FastAPI, ctx: ParseContext, store: ReceiptStore
) -> None:
    inbound = photo(app, store, caption="contanti")
    answer = lines(from_account="Contanti")
    run(app, ctx, inbound, store, fake(OCR), fake(FIELDS, answer), trip="Vacanza Zante - 2026")
    [draft] = drafts(app)
    assert (draft.draft.origin_text or "").startswith("contanti. Scontrino Space-Smash")
    [line] = draft.lines
    assert (line.from_account, line.tag) == ("Contanti", "Vacanza Zante - 2026")


def test_lines_that_do_not_match_the_receipt_are_flagged(
    app: FastAPI, ctx: ParseContext, store: ReceiptStore
) -> None:
    inbound = photo(app, store, caption="solo la mia metà 23,15")
    run(app, ctx, inbound, store, fake(OCR), fake(FIELDS, lines(amount="23.15")))
    [draft] = drafts(app)
    assert decode(draft.draft.review_note) == [
        note("receipt_lines_total", drafted="23.15", total="46.30")
    ]


@pytest.mark.parametrize(
    ("ocr", "answers"),
    [
        ("   ", ()),  # no text at all: not a receipt, or too dark
        (OCR, (FIELDS | {"total": None}, FIELDS | {"total": None})),  # no total read
    ],
)
def test_an_unreadable_photo_gets_a_reply_and_no_draft(
    app: FastAPI, ctx: ParseContext, store: ReceiptStore, ocr: str, answers: tuple[object, ...]
) -> None:
    inbound = photo(app, store)
    said = run(app, ctx, inbound, store, fake(ocr), fake(*answers))
    assert said == [(42, UNREADABLE)]
    assert drafts(app) == []  # never a guessed amount
    assert inbound.pending() == []


def test_a_model_that_is_down_leaves_the_photo_for_later(
    app: FastAPI, ctx: ParseContext, store: ReceiptStore
) -> None:
    inbound = photo(app, store)
    run(app, ctx, inbound, store, Down(messages=iter([])), fake())
    assert len(inbound.pending()) == 1
    assert drafts(app) == []


def test_without_a_vision_model_the_user_is_told(
    app: FastAPI, ctx: ParseContext, store: ReceiptStore
) -> None:
    inbound = photo(app, store)
    said = run(app, ctx, inbound, store, None, fake())
    assert said == [(42, NO_VISION)]
    assert inbound.pending() == []


class Chat:
    """A Telegram client that only records what is sent."""

    def __init__(self) -> None:
        self.sent: list[tuple[int, str, Any]] = []

    def get_updates(self, offset: int | None, timeout: int) -> list[dict[str, Any]]:
        return []

    def send_message(self, chat_id: int, text: str, buttons: Any = None) -> int:
        self.sent.append((chat_id, text, buttons))
        return 500 + len(self.sent)

    def edit_message_text(self, chat_id: int, message_id: int, text: str) -> None:
        pass

    def answer_callback_query(self, callback_id: str, text: str) -> None:
        pass

    def download_file(self, file_id: str) -> bytes:
        return b""


def test_a_receipt_draft_goes_to_the_chat_and_a_reply_corrects_it(
    app: FastAPI, ctx: ParseContext, store: ReceiptStore
) -> None:
    from lodestar.jobs.telegram_drafts import notify_drafts

    inbound = photo(app, store)
    run(app, ctx, inbound, store, fake(OCR), fake(FIELDS, lines()))
    repo = DraftRepository(app.state.engine)
    chat = Chat()
    assert notify_drafts(chat, repo, 42) == 1
    [draft] = drafts(app)
    assert chat.sent[0][2] == [("✅ Approva", f"approve:{draft.draft.id}:1"),
                               ("❌ Rifiuta", f"reject:{draft.draft.id}:1")]  # fmt: skip

    message = {"message_id": 10, "from": {"id": 42}, "chat": {"id": 42}, "date": SENT + 60,
               "text": "era contanti", "reply_to_message": {"message_id": 501}}  # fmt: skip
    raw = {"update_id": 10, "message": message}
    parsed = parse_update(raw)
    assert parsed is not None
    inbound.add(parsed, raw, parsed.sent_at)
    run(app, ctx, inbound, store, fake(), fake(lines(from_account="Contanti")))
    [fixed] = drafts(app)
    assert (fixed.draft.id, fixed.draft.version) == (draft.draft.id, 2)
    assert fixed.draft.source == "receipt"
    assert fixed.lines[0].from_account == "Contanti"


def test_the_inbox_shows_the_photo_of_a_receipt_draft(
    app: FastAPI, ctx: ParseContext, store: ReceiptStore
) -> None:
    from fastapi.testclient import TestClient

    inbound = photo(app, store)
    run(app, ctx, inbound, store, fake(OCR), fake(FIELDS, lines()))
    [draft] = drafts(app)
    typed = DraftRepository(app.state.engine).create([draft.lines[0]], "telegram", "pizza 46,30")
    client = TestClient(app)

    listed = {d["id"]: d for d in client.get("/api/drafts").json()}
    assert listed[draft.draft.id]["has_photo"] is True
    assert listed[typed.draft.id]["has_photo"] is False
    assert listed[draft.draft.id]["photo_text"] == OCR  # what the OCR model read (#156)
    assert listed[typed.draft.id]["photo_text"] is None

    shown = client.get(f"/api/drafts/{draft.draft.id}/photo")
    assert shown.status_code == 200
    assert shown.headers["content-type"] == "image/jpeg"
    assert shown.content.startswith(bytes([0xFF, 0xD8]))  # a JPEG
    assert client.get(f"/api/drafts/{typed.draft.id}/photo").status_code == 404
    assert client.get("/api/drafts/999/photo").status_code == 404
