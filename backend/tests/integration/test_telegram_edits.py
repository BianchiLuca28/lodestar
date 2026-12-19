"""Edited messages, messages Lodestar can't read, groups and forwards on Telegram (#254)."""

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from lodestar.adapters.db.drafts_repo import DraftRepository
from lodestar.adapters.db.inbound_repo import InboundRepository
from lodestar.adapters.db.trips_repo import TripRepository
from lodestar.adapters.receipt_store import ReceiptStore
from lodestar.ai.graphs.parse_message import ParseContext
from lodestar.config.catalog import catalog_of
from lodestar.config.loader import load_config
from lodestar.jobs.parse_inbound import parse_pending
from lodestar.jobs.relay_poll import relay_once
from lodestar.jobs.telegram_commands import handle_commands
from lodestar.jobs.telegram_drafts import answer_replies_to_decided, notify_drafts
from lodestar.jobs.telegram_edits import NOT_APPLIED, apply_edits
from lodestar.jobs.telegram_poll import ONLY_READABLE, RECEIVED, store_update

EXAMPLE = Path(__file__).parents[3] / "config.example"
USER = 42
TS = 1773516600  # 2026-03-14 19:30 UTC
NOW = datetime(2026, 3, 14, 19, 30, tzinfo=UTC)


def body(message_id: int, **fields: Any) -> dict[str, Any]:
    chat = {"id": USER, "type": "private"}
    return {"message_id": message_id, "from": {"id": USER}, "chat": chat, "date": TS} | fields


def sent(update_id: int, message_id: int, **fields: Any) -> dict[str, Any]:
    return {"update_id": update_id, "message": body(message_id, **fields)}


def edited(update_id: int, message_id: int, text: str) -> dict[str, Any]:
    return {
        "update_id": update_id,
        "edited_message": body(message_id, text=text, edit_date=TS + 60),
    }


class Chat:
    def __init__(self) -> None:
        self.sent: list[str] = []

    def send_message(self, chat_id: int, text: str, buttons: Any = None) -> int:
        self.sent.append(text)
        return 500 + len(self.sent)

    def edit_message_text(self, *args: Any) -> None:
        pass

    def download_file(self, file_id: str) -> bytes:
        raise AssertionError("nothing to download here")


def receive(app: FastAPI, chat: Chat, *updates: dict[str, Any]) -> InboundRepository:
    inbound = InboundRepository(app.state.engine)
    for raw in updates:
        store_update(chat, inbound, raw, USER, NOW, None)
    return inbound


class Parser(GenericFakeChatModel):
    """Reads the amount from the message: "pizza 15 contanti" → €15."""

    def invoke(self, messages: Any, *args: Any, **kwargs: Any) -> Any:
        text = str(messages[-1].content)
        amount = next(w for w in text.replace("\n", " ").split() if w.replace(",", "").isdigit())
        line = {
            "date_text": "ieri" if "ieri" in text else None,
            "amount": f"{amount}.00",
            "from_account": "Contanti" if "contanti" in text else "Banca Aurora",
            "to_account": None,
            "category": "🍝 Ristoranti",
            "subcategory": "Pizzeria",
            "note": "pizza",
            "tag": None,
        }
        return AIMessage(content=json.dumps({"lines": [line]}))


@pytest.fixture
def ctx() -> ParseContext:
    return ParseContext.from_config(load_config(EXAMPLE))


def run(app: FastAPI, chat: Chat, inbound: InboundRepository, ctx: ParseContext) -> None:
    """The Telegram job's steps after reading, in its order."""
    drafts = DraftRepository(app.state.engine)
    apply_edits(chat, inbound, drafts)
    handle_commands(chat, inbound, drafts, TripRepository(app.state.engine), NOW)
    answer_replies_to_decided(chat, inbound, drafts)
    parse_pending(Parser(messages=iter([])), ctx, inbound, drafts)
    notify_drafts(chat, drafts, USER, NOW)


def test_an_edit_before_reading_replaces_the_text(app: FastAPI, ctx: ParseContext) -> None:
    chat = Chat()
    inbound = receive(app, chat, sent(1, 10, text="pizza 12"), edited(2, 10, "pizza 15"))
    assert chat.sent == [RECEIVED]  # no "Ricevuto" for the edit
    run(app, chat, inbound, ctx)
    [draft] = DraftRepository(app.state.engine).by_status("pending")
    assert draft.lines[0].amount == Decimal("15.00")
    assert draft.draft.origin_text == "pizza 15"
    assert inbound.pending() == []


def test_an_edit_of_a_pending_draft_makes_a_new_version(app: FastAPI, ctx: ParseContext) -> None:
    chat = Chat()
    inbound = receive(app, chat, sent(1, 10, text="pizza 12"))
    run(app, chat, inbound, ctx)
    receive(app, chat, edited(2, 10, "pizza 15 contanti"))
    run(app, chat, inbound, ctx)
    [draft] = DraftRepository(app.state.engine).by_status("pending")
    assert draft.draft.version == 2
    assert (draft.lines[0].amount, draft.lines[0].from_account) == (Decimal("15.00"), "Contanti")
    assert draft.draft.origin_text == "pizza 15 contanti"
    assert chat.sent[-1].startswith(f"📝 Bozza #{draft.draft.id} (v2)")  # back with the buttons
    assert inbound.pending() == []


@pytest.mark.parametrize(
    ("decide", "answer"),
    [("approve", "già approvata: correggila in Movimenti"),
     ("reject", "già rifiutata: mandala come nuovo messaggio")],
)  # fmt: skip
def test_an_edit_of_a_decided_draft_says_where_to_go(
    app: FastAPI, ctx: ParseContext, decide: str, answer: str
) -> None:
    chat = Chat()
    inbound = receive(app, chat, sent(1, 10, text="pizza 12"))
    run(app, chat, inbound, ctx)
    drafts = DraftRepository(app.state.engine)
    [draft] = drafts.by_status("pending")
    assert draft.draft.id is not None
    if decide == "approve":
        drafts.approve(draft.draft.id, catalog_of(app.state.config))
    else:
        drafts.reject(draft.draft.id)
    receive(app, chat, edited(2, 10, "pizza 15"))
    run(app, chat, inbound, ctx)
    assert chat.sent[-1] == f"Bozza #{draft.draft.id} {answer}"
    assert drafts.get(draft.draft.id).draft.version == 1
    assert inbound.pending() == []


def test_an_edit_of_anything_else_is_not_applied(app: FastAPI, ctx: ParseContext) -> None:
    chat = Chat()
    inbound = receive(app, chat, sent(1, 10, text="/viaggio Lisbona 5"))
    run(app, chat, inbound, ctx)
    receive(app, chat, edited(2, 10, "/viaggio Porto 5"), edited(3, 99, "mai vista"))
    run(app, chat, inbound, ctx)
    assert chat.sent[-2:] == [NOT_APPLIED, NOT_APPLIED]
    assert [t.tag for t in TripRepository(app.state.engine).all()] == ["Vacanza Lisbona - 2026"]
    assert DraftRepository(app.state.engine).by_status(None) == []


@pytest.mark.parametrize("field", ["sticker", "voice", "location", "contact"])
def test_what_cannot_be_read_is_answered_once(app: FastAPI, ctx: ParseContext, field: str) -> None:
    chat = Chat()
    update = sent(1, 10, **{field: {"file_id": "x"}})
    inbound = receive(app, chat, update, update)  # Telegram sent it twice
    assert chat.sent == [ONLY_READABLE]
    assert inbound.pending() == []
    run(app, chat, inbound, ctx)
    assert DraftRepository(app.state.engine).by_status(None) == []


def test_from_the_relay_what_cannot_be_read_gets_the_note(app: FastAPI, tmp_path: Path) -> None:
    class Relay:
        queue = [sent(1, 10, sticker={"file_id": "x"})]

        def inbound(self) -> list[dict[str, Any]]:
            return list(self.queue)

        def ack(self, ids: list[int]) -> None:
            self.queue = []

    chat = Chat()
    inbound = InboundRepository(app.state.engine)
    relay_once(Relay(), chat, inbound, USER, NOW, ReceiptStore(tmp_path / "r"))
    assert chat.sent == [ONLY_READABLE] and inbound.pending() == []


def test_a_group_message_is_ignored_even_from_the_user(app: FastAPI) -> None:
    chat = Chat()
    group = sent(1, 10, text="pizza 12", chat={"id": -100, "type": "group"})
    inbound = receive(app, chat, group)
    assert inbound.pending() == [] and chat.sent == []


def test_a_forwarded_message_counts_ieri_from_when_it_was_written(
    app: FastAPI, ctx: ParseContext
) -> None:
    chat = Chat()
    written = int(datetime(2026, 3, 10, 12, tzinfo=UTC).timestamp())
    forwarded = sent(1, 10, text="ieri pizza 12", forward_origin={"type": "user", "date": written})
    inbound = receive(app, chat, forwarded)
    run(app, chat, inbound, ctx)
    [draft] = DraftRepository(app.state.engine).by_status("pending")
    assert draft.lines[0].date == date(2026, 3, 9)
