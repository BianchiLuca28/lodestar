"""The app stopped between two steps never leaves duplicates behind (#253).

"Stopped" is a `Killed` exception: a BaseException, so no `except Exception` catches it, like the
process ending at that line.
"""

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from lodestar.adapters.db.alerts_repo import SentAlertRepository
from lodestar.adapters.db.digests_repo import DigestRepository
from lodestar.adapters.db.drafts_repo import DraftRepository, MessageAlreadyHandled
from lodestar.adapters.db.inbound_repo import InboundRepository
from lodestar.adapters.db.tables import Transaction
from lodestar.adapters.db.trips_repo import TripRepository
from lodestar.adapters.telegram import parse_update
from lodestar.ai.graphs.parse_message import ParseContext
from lodestar.config.catalog import catalog_of
from lodestar.config.loader import load_config
from lodestar.domain.alerts import CouponReceived, alerts
from lodestar.domain.digest import build_digest
from lodestar.domain.ledger import LineInput
from lodestar.jobs.alerts import send_new
from lodestar.jobs.digest import digest_if_due
from lodestar.jobs.parse_inbound import parse_pending
from lodestar.jobs.telegram_commands import handle_commands
from lodestar.jobs.telegram_drafts import ALREADY, handle_callbacks, notify_drafts

EXAMPLE = Path(__file__).parents[3] / "config.example"
USER = 42
TS = 1773516600  # 2026-03-14 19:30 UTC
NOW = datetime(2026, 3, 14, 19, 30, tzinfo=UTC)


class Killed(BaseException):
    """The process ended here."""


def message(update_id: int, text: str, reply_to: int | None = None) -> dict[str, Any]:
    msg: dict[str, Any] = {
        "message_id": update_id,
        "from": {"id": USER},
        "chat": {"id": USER},
        "date": TS,
        "text": text,
    }
    if reply_to is not None:
        msg["reply_to_message"] = {"message_id": reply_to, "chat": {"id": USER}, "date": TS}
    return {"update_id": update_id, "message": msg}


def store(app: FastAPI, *updates: dict[str, Any]) -> InboundRepository:
    inbound = InboundRepository(app.state.engine)
    for raw in updates:
        parsed = parse_update(raw)
        assert parsed is not None
        inbound.add(parsed, raw, NOW)
    return inbound


def line(amount: str = "12.00") -> LineInput:
    return LineInput(
        date=date(2026, 3, 14),
        amount=Decimal(amount),
        from_account="Banca Aurora",
        to_account=None,
        category="🍝 Ristoranti",
        subcategory="Pizzeria",
        note="pizza",
        tag=None,
        exclude_from_stats=False,
    )


def model() -> GenericFakeChatModel:
    answer = {
        "date_text": None,
        "amount": "15.00",
        "from_account": "Banca Aurora",
        "to_account": None,
        "category": "🍝 Ristoranti",
        "subcategory": "Pizzeria",
        "note": "pizza",
        "tag": None,
    }
    content = json.dumps({"lines": [answer]})
    return GenericFakeChatModel(messages=iter([AIMessage(content=content)] * 5))


@pytest.fixture
def ctx() -> ParseContext:
    return ParseContext.from_config(load_config(EXAMPLE))


def test_stopped_right_after_the_draft_is_saved_no_second_draft(
    app: FastAPI, ctx: ParseContext
) -> None:
    inbound = store(app, message(1, "pizza 12"))
    drafts = DraftRepository(app.state.engine)
    [msg] = inbound.pending()
    # What the job saves for this message, then the process ends before anything else.
    drafts.create([line()], "telegram", "pizza 12", inbound_message_id=msg.id)
    parse_pending(model(), ctx, inbound, drafts)  # the next start
    assert len(drafts.by_status(None)) == 1
    assert inbound.pending() == []


def test_a_second_draft_for_the_same_message_is_refused(app: FastAPI) -> None:
    inbound = store(app, message(1, "pizza 12"))
    [msg] = inbound.pending()
    drafts = DraftRepository(app.state.engine)
    drafts.create([line()], "telegram", "pizza 12", inbound_message_id=msg.id)
    # The message is handled with its draft, so the second is refused before the insert (#262);
    # the unique index on drafts.inbound_message_id stays as the backstop.
    with pytest.raises((MessageAlreadyHandled, IntegrityError)):
        drafts.create([line()], "telegram", "pizza 12", inbound_message_id=msg.id)


def test_stopped_right_after_a_correction_is_saved_no_second_version(
    app: FastAPI, ctx: ParseContext
) -> None:
    drafts = DraftRepository(app.state.engine)
    stored = drafts.create([line()], "telegram", "pizza 12")
    assert stored.draft.id is not None
    drafts.mark_sent(stored.draft.id, NOW, message_id=500)
    inbound = store(app, message(2, "erano 15", reply_to=500))
    [reply] = inbound.pending()
    drafts.add_version(stored.draft.id, [line("15.00")], "ai", handled_message_id=reply.id)
    parse_pending(model(), ctx, inbound, drafts)  # the next start
    assert drafts.get(stored.draft.id).draft.version == 2
    assert inbound.pending() == []


class Chat:
    """Telegram, with the process ending at the first reply once `kill` is set."""

    def __init__(self, kill: bool = False) -> None:
        self.kill = kill
        self.sent: list[str] = []
        self.answers: list[str] = []

    def send_message(self, chat_id: int, text: str, buttons: Any = None) -> int:
        self.sent.append(text)
        if self.kill:
            self.kill = False
            raise Killed
        return 500 + len(self.sent)

    def edit_message_text(self, *args: Any) -> None:
        pass

    def answer_callback_query(self, callback_id: str, text: str) -> None:
        self.answers.append(text)


def commands(app: FastAPI, inbound: InboundRepository, chat: Chat) -> None:
    trips = TripRepository(app.state.engine)
    handle_commands(chat, inbound, DraftRepository(app.state.engine), trips, NOW)


def test_annulla_run_again_after_a_stop_cancels_one_thing(app: FastAPI) -> None:
    drafts = DraftRepository(app.state.engine)
    older = drafts.create([line()], "telegram", "cinema 9").draft.id
    newer = drafts.create([line()], "telegram", "pizza 12").draft.id
    inbound = store(app, message(3, "/annulla"))
    with pytest.raises(Killed):  # stopped while replying
        commands(app, inbound, Chat(kill=True))
    commands(app, inbound, Chat())  # the next start
    assert newer is not None and older is not None
    assert drafts.get(newer).draft.status == "rejected"
    assert drafts.get(older).draft.status == "pending"


def test_annulla_of_an_unread_message_run_again_cancels_one_thing(app: FastAPI) -> None:
    inbound = store(app, message(1, "cinema 9"), message(2, "pizza 12"), message(3, "/annulla"))
    with pytest.raises(Killed):
        commands(app, inbound, Chat(kill=True))
    commands(app, inbound, Chat())
    assert [m.text for m in inbound.pending()] == ["cinema 9"]


def test_viaggio_run_again_after_a_stop_opens_one_trip(app: FastAPI) -> None:
    inbound = store(app, message(1, "/viaggio Lisbona 5"))
    with pytest.raises(Killed):
        commands(app, inbound, Chat(kill=True))
    chat = Chat()
    commands(app, inbound, chat)
    trips = TripRepository(app.state.engine).all()
    assert len(trips) == 1
    assert chat.sent == []  # handled already: no second answer


def test_a_draft_sent_twice_after_a_stop_is_harmless(app: FastAPI) -> None:
    drafts = DraftRepository(app.state.engine)
    draft_id = drafts.create([line()], "telegram", "pizza 12").draft.id
    chat = Chat(kill=True)
    with pytest.raises(Killed):  # Telegram took it, the app stopped before saving its id
        notify_drafts(chat, drafts, USER, NOW)
    notify_drafts(chat, drafts, USER, NOW)  # the next start sends it again
    assert len(chat.sent) == 2
    inbound = InboundRepository(app.state.engine)
    for update_id, message_id in ((10, 501), (11, 502)):  # ✅ on each copy
        raw = {
            "update_id": update_id,
            "callback_query": {
                "id": f"cb{update_id}",
                "from": {"id": USER},
                "data": f"approve:{draft_id}",
                "message": {"message_id": message_id, "chat": {"id": USER}, "date": TS},
            },
        }
        parsed = parse_update(raw)
        assert parsed is not None
        inbound.add(parsed, raw, NOW)
    handle_callbacks(chat, inbound, drafts, catalog_of(app.state.config))
    assert chat.answers[-1] == ALREADY["approved"]  # the second copy can't approve it again
    with Session(app.state.engine) as session:
        assert len(session.exec(select(Transaction)).all()) == 1


class Send:
    def __init__(self, kill: bool = False, fail: bool = False) -> None:
        self.kill, self.fail = kill, fail
        self.texts: list[str] = []

    def __call__(self, text: str) -> None:
        if self.fail:
            self.fail = False
            raise ConnectionError("no network")
        self.texts.append(text)
        if self.kill:
            self.kill = False
            raise Killed  # Telegram took it, then the process ended


def digest(app: FastAPI, send: Send) -> None:
    def build(today: date) -> Any:
        return build_digest(today, [], [], Decimal("100.00"), [])

    digest_if_due(
        date(2026, 4, 1), NOW, DigestRepository(app.state.engine), build, lambda f: None, "—", send
    )


def test_a_digest_sent_just_before_a_stop_is_not_sent_again(app: FastAPI) -> None:
    send = Send(kill=True)
    with pytest.raises(Killed):
        digest(app, send)
    digest(app, send)  # the next hour
    assert len(send.texts) == 1


def test_a_digest_that_failed_to_send_is_sent_next_hour(app: FastAPI) -> None:
    send = Send(fail=True)
    digest(app, send)
    digest(app, send)
    assert len(send.texts) == 1


def found() -> Any:
    coupons = [CouponReceived(41, date(2027, 1, 15), Decimal("26.25"), None)]
    return alerts(date(2027, 1, 20), [], None, coupons, [], [])


def test_an_alert_sent_just_before_a_stop_is_not_sent_again(app: FastAPI) -> None:
    send = Send(kill=True)
    with pytest.raises(Killed):
        send_new(found(), date(2027, 1, 20), NOW, SentAlertRepository(app.state.engine), send)
    send_new(found(), date(2027, 1, 20), NOW, SentAlertRepository(app.state.engine), send)
    assert len(send.texts) == 1


def test_an_alert_that_failed_to_send_is_sent_next_hour(app: FastAPI) -> None:
    send = Send(fail=True)
    send_new(found(), date(2027, 1, 20), NOW, SentAlertRepository(app.state.engine), send)
    send_new(found(), date(2027, 1, 20), NOW, SentAlertRepository(app.state.engine), send)
    assert len(send.texts) == 1
