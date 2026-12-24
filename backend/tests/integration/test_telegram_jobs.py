"""The Telegram job is split (#262): polling, button presses and commands in one job, parsing
and receipt reading in another, so a slow message never delays ✅/❌."""

import json
import threading
import time
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from lodestar.adapters.db.drafts_repo import DraftRepository, MessageAlreadyHandled
from lodestar.adapters.db.inbound_repo import InboundRepository
from lodestar.adapters.db.trips_repo import TripRepository
from lodestar.adapters.telegram import Buttons, parse_update
from lodestar.ai.graphs.parse_message import ParseContext
from lodestar.config.catalog import catalog_of
from lodestar.config.loader import load_config
from lodestar.domain.ledger import LineInput
from lodestar.jobs.parse_inbound import parse_pending
from lodestar.jobs.telegram_jobs import TelegramJobs

EXAMPLE = Path(__file__).parents[3] / "config.example"
USER = 42
NOW_TS = 1773516600  # 2026-03-14 19:30 UTC


class FakeClient:
    def __init__(self, send_delay: float = 0) -> None:
        self.sent: list[tuple[int, str, Buttons | None]] = []
        self.edited: list[tuple[int, int, str]] = []
        self.answered: list[tuple[str, str]] = []
        self.send_delay = send_delay

    def get_updates(self, offset: int | None, timeout: int) -> list[dict[str, Any]]:
        return []

    def send_message(self, chat_id: int, text: str, buttons: Buttons | None = None) -> int:
        time.sleep(self.send_delay)
        self.sent.append((chat_id, text, buttons))
        return 500 + len(self.sent)

    def edit_message_text(self, chat_id: int, message_id: int, text: str) -> None:
        self.edited.append((chat_id, message_id, text))

    def answer_callback_query(self, callback_id: str, text: str) -> None:
        self.answered.append((callback_id, text))


def pizza() -> LineInput:
    return LineInput(date=date(2026, 3, 14), amount=Decimal("30.50"), from_account="Banca Aurora",
                     to_account=None, category="🍝 Ristoranti", subcategory="Pizzeria",
                     note="Zi Nenè", tag=None, exclude_from_stats=False)  # fmt: skip


def store(inbound: InboundRepository, raw: dict[str, Any]) -> int:
    parsed = parse_update(raw)
    assert parsed is not None
    assert inbound.add(parsed, raw, parsed.sent_at)
    [stored] = [m for m in inbound.pending() if m.telegram_update_id == raw["update_id"]]
    assert stored.id is not None
    return stored.id


def text_update(update_id: int, text: str) -> dict[str, Any]:
    message = {"message_id": update_id, "from": {"id": USER}, "chat": {"id": USER},
               "date": NOW_TS, "text": text}  # fmt: skip
    return {"update_id": update_id, "message": message}


def press_update(update_id: int, data: str) -> dict[str, Any]:
    return {"update_id": update_id, "callback_query": {
        "id": f"cb{update_id}", "from": {"id": USER}, "data": data,
        "message": {"message_id": 501, "chat": {"id": USER}, "date": NOW_TS}}}  # fmt: skip


def jobs(app: FastAPI, client: FakeClient, parse: Any = lambda: None) -> TelegramJobs:
    return TelegramJobs(
        client=client,
        inbound=InboundRepository(app.state.engine),
        drafts=DraftRepository(app.state.engine),
        trips=TripRepository(app.state.engine),
        user=USER,
        poll=lambda: None,
        catalog=lambda: catalog_of(app.state.config),
        on_approved=lambda: None,
        plan=None,
        parse=parse,
    )


def test_a_slow_parse_does_not_delay_a_button_press(app: FastAPI) -> None:
    reading, release = threading.Event(), threading.Event()

    def slow_parse() -> None:  # a receipt that takes minutes to read
        reading.set()
        assert release.wait(10)

    client = FakeClient()
    telegram = jobs(app, client, parse=slow_parse)
    parsing = threading.Thread(target=telegram.parse_tick)
    parsing.start()
    try:
        assert reading.wait(5)
        drafts = DraftRepository(app.state.engine)
        draft_id = drafts.create([pizza()], "telegram", "pizza").draft.id
        store(InboundRepository(app.state.engine), press_update(1, f"approve:{draft_id}"))

        started = time.monotonic()
        telegram.telegram_tick()

        assert time.monotonic() - started < 5
        assert parsing.is_alive()  # the parse is still reading
        assert drafts.get(draft_id).draft.status == "approved"
        assert client.answered == [("cb1", "✅ Approvata")]
    finally:
        release.set()
        parsing.join(10)


def test_both_jobs_sending_at_once_send_a_draft_once(app: FastAPI) -> None:
    client = FakeClient(send_delay=0.2)
    telegram = jobs(app, client)
    DraftRepository(app.state.engine).create([pizza()], "telegram", "pizza")

    runs = [threading.Thread(target=telegram.parse_tick),
            threading.Thread(target=telegram.telegram_tick)]  # fmt: skip
    for run in runs:
        run.start()
    for run in runs:
        run.join(10)

    assert len(client.sent) == 1


def test_a_message_cancelled_while_it_is_read_makes_no_draft(app: FastAPI) -> None:
    inbound = InboundRepository(app.state.engine)
    drafts = DraftRepository(app.state.engine)
    message_id = store(inbound, text_update(1, "pizza 30,50"))
    line = {"date_text": None, "amount": "30.50", "from_account": "Banca Aurora",
            "to_account": None, "category": "🍝 Ristoranti", "subcategory": "Pizzeria",
            "note": "pizza", "tag": None}  # fmt: skip

    class CancelledMeanwhile(GenericFakeChatModel):
        def invoke(self, *args: Any, **kwargs: Any) -> Any:
            # /annulla handled by the Telegram job while the model reads the message
            stored = inbound.get(message_id)
            assert stored is not None
            inbound.mark_processed(message_id, when=stored.sent_at)
            return super().invoke(*args, **kwargs)

    model = CancelledMeanwhile(messages=iter([AIMessage(json.dumps({"lines": [line]}))]))
    ctx = ParseContext.from_config(load_config(EXAMPLE))

    told: list[str] = []
    parse_pending(model, ctx, inbound, drafts, say=lambda chat, text: told.append(text))

    assert drafts.by_status("pending") == []
    assert drafts.by_inbound_message(message_id) is None
    stored = inbound.get(message_id)
    assert stored is not None and stored.attempts == 0 and stored.error is None  # not a failure
    assert told == []


def test_a_draft_or_version_from_a_handled_message_is_refused(app: FastAPI) -> None:
    from datetime import UTC, datetime

    inbound = InboundRepository(app.state.engine)
    drafts = DraftRepository(app.state.engine)
    first = store(inbound, text_update(1, "pizza"))
    draft_id = drafts.create([pizza()], "telegram", "pizza", inbound_message_id=first).draft.id
    assert draft_id is not None
    reply = store(inbound, text_update(2, "erano 15"))
    inbound.mark_processed(first, reply, when=datetime.now(UTC))

    with pytest.raises(MessageAlreadyHandled):
        drafts.create([pizza()], "telegram", "pizza", inbound_message_id=first)
    with pytest.raises(MessageAlreadyHandled):
        drafts.add_version(draft_id, [pizza()], "ai", None, handled_message_id=reply)
    assert len(drafts.by_status("pending")) == 1
    assert len(drafts.get(draft_id).versions) == 1
