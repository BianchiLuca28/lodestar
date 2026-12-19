"""Replies understood however the user makes them, and buttons that know their version (#255)."""

import json
from datetime import UTC, datetime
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
from lodestar.ai.graphs.parse_message import ParseContext
from lodestar.config.catalog import catalog_of
from lodestar.config.loader import load_config
from lodestar.jobs.parse_inbound import parse_pending
from lodestar.jobs.telegram_commands import handle_commands
from lodestar.jobs.telegram_drafts import (
    CLOSED,
    SUPERSEDED,
    answer_replies_to_decided,
    handle_callbacks,
    notify_drafts,
)
from lodestar.jobs.telegram_edits import apply_edits
from lodestar.jobs.telegram_poll import RECEIVED, store_update
from lodestar.jobs.telegram_replies import HINT

EXAMPLE = Path(__file__).parents[3] / "config.example"
USER = 42
TS = 1773516600  # 2026-03-14 19:30 UTC
NOW = datetime(2026, 3, 14, 19, 30, tzinfo=UTC)
BOT = {"id": 999, "is_bot": True, "first_name": "Lodestar"}


def body(message_id: int, ts: int = TS, **fields: Any) -> dict[str, Any]:
    chat = {"id": USER, "type": "private"}
    return {"message_id": message_id, "from": {"id": USER}, "chat": chat, "date": ts} | fields


def sent(update_id: int, message_id: int, text: str, **fields: Any) -> dict[str, Any]:
    return {"update_id": update_id, "message": body(message_id, text=text, **fields)}


def replying(update_id: int, message_id: int, text: str, to: dict[str, Any]) -> dict[str, Any]:
    return sent(update_id, message_id, text, reply_to_message=to)


def bot_message(message_id: int, text: str, ts: int = TS) -> dict[str, Any]:
    return {"message_id": message_id, "from": BOT, "chat": {"id": USER}, "date": ts, "text": text}


def own_message(message_id: int, text: str) -> dict[str, Any]:
    return body(message_id, text=text)


def press(update_id: int, data: str, message_id: int) -> dict[str, Any]:
    return {
        "update_id": update_id,
        "callback_query": {
            "id": f"cb{update_id}",
            "from": {"id": USER},
            "data": data,
            "message": {"message_id": message_id, "chat": {"id": USER}, "date": TS},
        },
    }


class Chat:
    def __init__(self) -> None:
        self.sent: list[str] = []
        self.answers: list[str] = []
        self.next_id = 500

    def send_message(self, chat_id: int, text: str, buttons: Any = None) -> int:
        self.sent.append(text)
        self.next_id += 1
        return self.next_id

    def edit_message_text(self, *args: Any) -> None:
        pass

    def answer_callback_query(self, callback_id: str, text: str) -> None:
        self.answers.append(text)


class Parser(GenericFakeChatModel):
    """Reads the last number in the user's words as the amount."""

    def invoke(self, messages: Any, *args: Any, **kwargs: Any) -> Any:
        words = str(messages[-1].content).replace("\n", " ").split()
        amount = [w for w in words if w.isdigit()][-1]
        line = {
            "date_text": None,
            "amount": f"{amount}.00",
            "from_account": "Banca Aurora",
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


def receive(app: FastAPI, chat: Chat, *updates: dict[str, Any], relay: bool = False) -> None:
    inbound = InboundRepository(app.state.engine)
    for raw in updates:
        store_update(chat, inbound, raw, USER, NOW, None, say_received=not relay)


def run(app: FastAPI, chat: Chat, ctx: ParseContext, model: Any = None) -> None:
    """The Telegram job's steps after reading, in its order."""
    inbound = InboundRepository(app.state.engine)
    drafts = DraftRepository(app.state.engine)
    handle_callbacks(chat, inbound, drafts, catalog_of(app.state.config))
    apply_edits(chat, inbound, drafts)
    handle_commands(chat, inbound, drafts, TripRepository(app.state.engine), NOW)
    answer_replies_to_decided(chat, inbound, drafts)
    say = lambda chat_id, text: chat.sent.append(text)  # noqa: E731
    parse_pending(model or Parser(messages=iter([])), ctx, inbound, drafts, say=say)
    notify_drafts(chat, drafts, USER, NOW)


def only_draft(app: FastAPI) -> Any:
    [draft] = DraftRepository(app.state.engine).by_status(None)
    return draft


def test_a_reply_to_your_own_message_corrects_its_draft(app: FastAPI, ctx: ParseContext) -> None:
    chat = Chat()
    receive(app, chat, sent(1, 10, "pizza 12"))
    run(app, chat, ctx)
    receive(app, chat, replying(2, 11, "erano 15", own_message(10, "pizza 12")))
    run(app, chat, ctx)
    draft = only_draft(app)
    assert (draft.draft.version, draft.lines[0].amount) == (2, Decimal("15.00"))


def test_a_reply_to_the_ricevuto_corrects_its_draft(app: FastAPI, ctx: ParseContext) -> None:
    chat = Chat()
    receive(app, chat, sent(1, 10, "pizza 12"))
    assert chat.sent == [RECEIVED]
    ricevuto_id = chat.next_id  # the id Telegram gave the "Ricevuto"
    run(app, chat, ctx)
    receive(app, chat, replying(2, 11, "erano 15", bot_message(ricevuto_id, RECEIVED)))
    run(app, chat, ctx)
    assert only_draft(app).draft.version == 2


def test_a_reply_to_the_relays_ricevuto_finds_the_message_sent_just_before(
    app: FastAPI, ctx: ParseContext
) -> None:
    chat = Chat()
    receive(app, chat, sent(1, 10, "pizza 12"), relay=True)
    run(app, chat, ctx)
    relay_ricevuto = bot_message(77, "📥 Ricevuto, lo elaboro appena il PC è acceso", ts=TS + 1)
    receive(app, chat, replying(2, 11, "erano 15", relay_ricevuto), relay=True)
    run(app, chat, ctx)
    assert only_draft(app).draft.version == 2


def test_a_reply_to_your_own_approved_message_says_where_to_go(
    app: FastAPI, ctx: ParseContext
) -> None:
    chat = Chat()
    receive(app, chat, sent(1, 10, "pizza 12"))
    run(app, chat, ctx)
    draft = only_draft(app)
    DraftRepository(app.state.engine).approve(draft.draft.id, catalog_of(app.state.config))
    receive(app, chat, replying(2, 11, "erano 15", own_message(10, "pizza 12")))
    run(app, chat, ctx)
    assert chat.sent[-1] == f"Bozza #{draft.draft.id} {CLOSED['approved']}"


def test_a_reply_to_a_digest_gets_a_hint_and_no_expense(app: FastAPI, ctx: ParseContext) -> None:
    chat = Chat()
    digest = bot_message(300, "📊 Riepilogo di marzo 2026", ts=TS - 86400)
    receive(app, chat, replying(1, 10, "pizza 12", digest))
    run(app, chat, ctx)
    assert chat.sent[-1] == HINT
    assert DraftRepository(app.state.engine).by_status(None) == []


def test_buttons_carry_the_version(app: FastAPI, ctx: ParseContext) -> None:
    class Buttons(Chat):
        def __init__(self) -> None:
            super().__init__()
            self.buttons: list[Any] = []

        def send_message(self, chat_id: int, text: str, buttons: Any = None) -> int:
            self.buttons.append(buttons)
            return super().send_message(chat_id, text, buttons)

    chat = Buttons()
    receive(app, chat, sent(1, 10, "pizza 12"))
    run(app, chat, ctx)
    draft_id = only_draft(app).draft.id
    assert chat.buttons[-1] == [("✅ Approva", f"approve:{draft_id}:1"),
                                ("❌ Rifiuta", f"reject:{draft_id}:1")]  # fmt: skip


def two_versions(app: FastAPI, chat: Chat, ctx: ParseContext) -> tuple[int, int, int]:
    """A draft corrected once: (its id, v1's message, v2's message)."""
    receive(app, chat, sent(1, 10, "pizza 12"))
    run(app, chat, ctx)
    v1 = chat.next_id
    draft_id = only_draft(app).draft.id
    receive(app, chat, replying(2, 11, "erano 15", bot_message(v1, "📝 Bozza")))
    run(app, chat, ctx)
    return draft_id, v1, chat.next_id


def test_a_press_on_an_old_version_is_refused(app: FastAPI, ctx: ParseContext) -> None:
    chat = Chat()
    draft_id, v1, v2 = two_versions(app, chat, ctx)
    receive(app, chat, press(3, f"approve:{draft_id}:1", v1))
    run(app, chat, ctx)
    assert chat.answers[-1] == SUPERSEDED
    assert only_draft(app).draft.status == "pending"
    receive(app, chat, press(4, f"approve:{draft_id}:2", v2))
    run(app, chat, ctx)
    assert only_draft(app).draft.status == "approved"


def test_old_buttons_without_a_version_still_work(app: FastAPI, ctx: ParseContext) -> None:
    chat = Chat()
    receive(app, chat, sent(1, 10, "pizza 12"))
    run(app, chat, ctx)
    draft_id = only_draft(app).draft.id
    receive(app, chat, press(2, f"reject:{draft_id}", chat.next_id))
    run(app, chat, ctx)
    assert only_draft(app).draft.status == "rejected"


def test_a_press_sent_after_a_correction_is_refused_and_the_new_version_comes(
    app: FastAPI, ctx: ParseContext
) -> None:
    chat = Chat()
    receive(app, chat, sent(1, 10, "pizza 12"))
    run(app, chat, ctx)
    v1, draft_id = chat.next_id, only_draft(app).draft.id
    receive(
        app,
        chat,
        replying(2, 11, "erano 15", bot_message(v1, "📝 Bozza")),
        press(3, f"approve:{draft_id}:1", v1),
    )
    run(app, chat, ctx)
    draft = only_draft(app)
    assert chat.answers[-1] == SUPERSEDED
    assert (draft.draft.status, draft.draft.version) == ("pending", 2)
    assert chat.sent[-1].startswith(f"📝 Bozza #{draft_id} (v2)")


def test_a_press_sent_before_a_correction_decides_and_the_correction_is_answered(
    app: FastAPI, ctx: ParseContext
) -> None:
    chat = Chat()
    receive(app, chat, sent(1, 10, "pizza 12"))
    run(app, chat, ctx)
    v1, draft_id = chat.next_id, only_draft(app).draft.id
    receive(
        app,
        chat,
        press(2, f"approve:{draft_id}:1", v1),
        replying(3, 11, "erano 15", bot_message(v1, "📝 Bozza")),
    )
    run(app, chat, ctx)
    draft = only_draft(app)
    assert (draft.draft.status, draft.draft.version) == ("approved", 1)
    assert chat.sent[-1] == f"Bozza #{draft_id} {CLOSED['approved']}"


def test_a_correction_beaten_by_the_inbox_is_answered(app: FastAPI, ctx: ParseContext) -> None:
    chat = Chat()
    receive(app, chat, sent(1, 10, "pizza 12"))
    run(app, chat, ctx)
    draft_id = only_draft(app).draft.id
    drafts = DraftRepository(app.state.engine)

    class ApprovedMeanwhile(Parser):
        def invoke(self, *args: Any, **kwargs: Any) -> Any:
            if drafts.get(draft_id).draft.status == "pending":  # the Inbox approves it now
                drafts.approve(draft_id, catalog_of(app.state.config))
            return super().invoke(*args, **kwargs)

    receive(app, chat, replying(2, 11, "erano 15", bot_message(chat.next_id, "📝 Bozza")))
    run(app, chat, ctx, model=ApprovedMeanwhile(messages=iter([])))
    assert chat.sent[-1] == f"Bozza #{draft_id} {CLOSED['approved']}"
