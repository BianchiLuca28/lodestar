"""One message that keeps failing never blocks the ones after it (#252)."""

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
from lodestar.adapters.telegram import TelegramError, parse_update
from lodestar.ai.graphs.parse_message import ParseContext
from lodestar.config.loader import load_config
from lodestar.domain.ledger import LineInput
from lodestar.jobs import telegram_commands
from lodestar.jobs.parse_inbound import CANT_READ, parse_pending
from lodestar.jobs.relay_poll import relay_once
from lodestar.jobs.telegram_commands import COMMAND_FAILED, handle_commands
from lodestar.jobs.telegram_drafts import TELEGRAM_LIMIT, notify_drafts
from lodestar.jobs.telegram_poll import CANT_DOWNLOAD, poll_once

EXAMPLE = Path(__file__).parents[3] / "config.example"
USER = 42
TS = 1773516600  # 2026-03-14 19:30 UTC
NOW = datetime(2026, 3, 14, 19, 30, tzinfo=UTC)


def message(update_id: int, **body: Any) -> dict[str, Any]:
    msg = {"message_id": update_id, "from": {"id": USER}, "chat": {"id": USER}, "date": TS}
    return {"update_id": update_id, "message": msg | body}


def answer(note: str = "pizza", amount: str = "12.00") -> str:
    line = {
        "date_text": None,
        "amount": amount,
        "from_account": "Banca Aurora",
        "to_account": None,
        "category": "🍝 Ristoranti",
        "subcategory": "Pizzeria",
        "note": note,
        "tag": None,
    }
    return json.dumps({"lines": [line]})


class Model(GenericFakeChatModel):
    """Answers every message, but raises on one that mentions BOOM; or is off altogether."""

    off: bool = False

    def invoke(self, messages: Any, *args: Any, **kwargs: Any) -> Any:
        if self.off:
            raise ConnectionError("ollama is off")
        if "BOOM" in str(messages[-1].content):
            raise ValueError("the model choked on it")
        return AIMessage(content=answer())


@pytest.fixture
def ctx() -> ParseContext:
    return ParseContext.from_config(load_config(EXAMPLE))


def store(app: FastAPI, *updates: dict[str, Any]) -> InboundRepository:
    inbound = InboundRepository(app.state.engine)
    for raw in updates:
        parsed = parse_update(raw)
        assert parsed is not None
        inbound.add(parsed, raw, NOW)
    return inbound


def run(
    app: FastAPI, ctx: ParseContext, inbound: InboundRepository, said: list[Any], **kw: Any
) -> int:
    model = Model(messages=iter([]), **kw)
    drafts = DraftRepository(app.state.engine)
    return parse_pending(model, ctx, inbound, drafts, say=lambda c, t: said.append((c, t)))


def test_a_message_that_keeps_failing_never_blocks_the_next(
    app: FastAPI, ctx: ParseContext
) -> None:
    inbound = store(app, message(1, text="BOOM 12"), message(2, text="pizza 12"))
    said: list[Any] = []
    run(app, ctx, inbound, said)
    drafts = DraftRepository(app.state.engine).by_status("pending")
    assert [d.draft.origin_text for d in drafts] == ["pizza 12"]  # the next one went on
    assert [m.text for m in inbound.pending()] == ["BOOM 12"]  # tried again later
    run(app, ctx, inbound, said)
    assert said == []
    run(app, ctx, inbound, said)  # the third failure gives up
    assert inbound.pending() == []
    [failed] = inbound.failed()
    assert (failed.text, failed.attempts) == ("BOOM 12", 3)
    assert "choked" in (failed.error or "")
    assert said == [(USER, CANT_READ)]


def test_a_model_that_is_off_counts_no_attempts(app: FastAPI, ctx: ParseContext) -> None:
    inbound = store(app, message(1, text="pizza 12"), message(2, text="cinema 9"))
    said: list[Any] = []
    for _ in range(4):
        assert run(app, ctx, inbound, said, off=True) == 0
    assert [(m.text, m.attempts) for m in inbound.pending()] == [("pizza 12", 0), ("cinema 9", 0)]
    assert inbound.failed() == [] and said == []


def test_a_receipt_that_keeps_failing_is_given_up_too(
    app: FastAPI, ctx: ParseContext, tmp_path: Path
) -> None:
    from lodestar.jobs.parse_inbound import Receipts

    class Vision(GenericFakeChatModel):
        def invoke(self, *args: Any, **kwargs: Any) -> Any:
            raise ValueError("cannot render this image")

    photos = ReceiptStore(tmp_path / "receipts")
    inbound = InboundRepository(app.state.engine)
    raw = message(1, photo=[{"file_id": "big"}])
    parsed = parse_update(raw)
    assert parsed is not None
    inbound.add(parsed, raw, NOW, file_path=photos.save("1", _jpeg()))
    inbound2 = store(app, message(2, text="pizza 12"))
    said: list[Any] = []
    receipts = Receipts(Vision(messages=iter([])), photos, lambda c, t: said.append((c, t)))
    drafts = DraftRepository(app.state.engine)
    for _ in range(3):
        parse_pending(Model(messages=iter([])), ctx, inbound2, drafts, receipts=receipts)
    assert [d.draft.origin_text for d in drafts.by_status("pending")] == ["pizza 12"]
    assert [m.kind for m in inbound.failed()] == ["photo"]
    assert said[-1] == (USER, CANT_READ)


def _jpeg() -> bytes:
    import io

    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (40, 60), "white").save(out, "JPEG")
    return out.getvalue()


def test_messages_that_can_never_be_read_are_handled_at_once(
    app: FastAPI, ctx: ParseContext
) -> None:
    inbound = store(
        app,
        message(1, document={"file_id": "zip", "mime_type": "application/zip"}),
        message(2, text="   "),
        message(3, photo=[{"file_id": "big"}]),  # stored without its file
    )
    run(app, ctx, inbound, [])
    assert inbound.pending() == [] and inbound.failed() == []


class Sender:
    def __init__(self, refuse: set[str] | None = None, down: bool = False) -> None:
        self.refuse = refuse or set()
        self.down = down
        self.sent: list[str] = []

    def send_message(self, chat_id: int, text: str, buttons: Any = None) -> int:
        if self.down:
            raise TelegramError("sendMessage", None, "ConnectError")
        if any(word in text for word in self.refuse):
            raise TelegramError("sendMessage", 400, "Bad Request: can't parse entities")
        self.sent.append(text)
        return len(self.sent)

    def edit_message_text(self, *args: Any) -> None:
        pass


def line(note: str) -> LineInput:
    return LineInput(
        date=date(2026, 3, 1),
        amount=Decimal("20.00"),
        from_account="Banca Aurora",
        to_account=None,
        category="🍝 Ristoranti",
        subcategory="Pizzeria",
        note=note,
        tag=None,
        exclude_from_stats=False,
    )


def draft(app: FastAPI, note: str, lines: int = 1) -> int:
    drafts = DraftRepository(app.state.engine)
    stored = drafts.create([line(note) for _ in range(lines)], "telegram", note)
    assert stored.draft.id is not None
    return stored.draft.id


def test_a_draft_telegram_keeps_refusing_is_skipped_after_three_tries(app: FastAPI) -> None:
    drafts = DraftRepository(app.state.engine)
    refused, fine = draft(app, "rifiutata"), draft(app, "cinema")
    client = Sender(refuse={"rifiutata"})
    assert notify_drafts(client, drafts, USER, NOW) == 1  # the next one is still sent
    assert any("cinema" in text for text in client.sent)
    notify_drafts(client, drafts, USER, NOW)
    notify_drafts(client, drafts, USER, NOW)
    assert drafts.unsent_telegram() == []
    stored = drafts.get(refused)
    assert stored.draft.status == "pending" and stored.draft.telegram_attempts == 3  # in the Inbox
    assert drafts.get(fine).draft.telegram_attempts == 0


def test_no_answer_from_telegram_counts_no_tries(app: FastAPI) -> None:
    drafts = DraftRepository(app.state.engine)
    draft(app, "cinema")
    for _ in range(4):
        assert notify_drafts(Sender(down=True), drafts, USER, NOW) == 0
    [unsent] = drafts.unsent_telegram()
    assert unsent.draft.telegram_attempts == 0


def test_a_long_draft_is_cut_to_what_telegram_takes(app: FastAPI) -> None:
    draft(app, "spesa " + "x" * 60, lines=120)
    client = Sender()
    assert notify_drafts(client, DraftRepository(app.state.engine), USER, NOW) == 1
    assert len(client.sent[0]) <= TELEGRAM_LIMIT
    assert client.sent[0].endswith("…")


class Files:
    """Telegram for the poller and the relay: `big` fails to download, as Telegram answers."""

    def __init__(self, error: Exception) -> None:
        self.error = error
        self.sent: list[str] = []
        self.updates: list[dict[str, Any]] = []

    def get_updates(self, offset: int | None, timeout: int) -> list[dict[str, Any]]:
        return [u for u in self.updates if offset is None or u["update_id"] >= offset]

    def send_message(self, chat_id: int, text: str, buttons: Any = None) -> int:
        self.sent.append(text)
        return len(self.sent)

    def download_file(self, file_id: str) -> bytes:
        raise self.error


def test_a_photo_that_keeps_failing_to_download_is_given_up_when_polling(
    app: FastAPI, tmp_path: Path
) -> None:
    repo = InboundRepository(app.state.engine)
    photos = ReceiptStore(tmp_path / "receipts")
    client = Files(TelegramError("getFile", 500, "Internal Server Error"))
    client.updates = [message(1, photo=[{"file_id": "big"}]), message(2, text="pizza 12")]
    for _ in range(2):
        with pytest.raises(TelegramError):
            poll_once(client, repo, USER, NOW, photos=photos)
    poll_once(client, repo, USER, NOW, photos=photos)  # the third: given up, the next one stored
    assert [m.text for m in repo.pending()] == ["pizza 12"]
    assert CANT_DOWNLOAD in client.sent
    assert repo.next_offset() == 3


class Relay:
    def __init__(self, updates: list[dict[str, Any]]) -> None:
        self.queue = list(updates)

    def inbound(self) -> list[dict[str, Any]]:
        return list(self.queue)

    def ack(self, update_ids: list[int]) -> None:
        self.queue = [u for u in self.queue if u["update_id"] not in update_ids]


def test_a_photo_that_keeps_failing_to_download_is_given_up_from_the_relay(
    app: FastAPI, tmp_path: Path
) -> None:
    repo = InboundRepository(app.state.engine)
    photos = ReceiptStore(tmp_path / "receipts")
    relay = Relay([message(1, photo=[{"file_id": "big"}]), message(2, text="pizza 12")])
    client = Files(TelegramError("getFile", 500, "Internal Server Error"))
    for _ in range(2):
        with pytest.raises(TelegramError):
            relay_once(relay, client, repo, USER, NOW, photos)
    relay_once(relay, client, repo, USER, NOW, photos)
    assert relay.queue == []
    assert [m.text for m in repo.pending()] == ["pizza 12"]
    assert CANT_DOWNLOAD in client.sent


def test_no_network_counts_no_download_tries(app: FastAPI, tmp_path: Path) -> None:
    repo = InboundRepository(app.state.engine)
    client = Files(TelegramError("getFile", None, "ConnectError"))
    client.updates = [message(1, photo=[{"file_id": "big"}])]
    for _ in range(4):
        with pytest.raises(TelegramError):
            poll_once(client, repo, USER, NOW, photos=ReceiptStore(tmp_path / "r"))
    assert CANT_DOWNLOAD not in client.sent and repo.next_offset() is None


def test_a_command_whose_answer_fails_is_still_handled(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(self: Any) -> str:
        raise RuntimeError("plan unreadable")

    monkeypatch.setattr(telegram_commands._Bot, "stato", broken)
    inbound = store(app, message(1, text="/stato"), message(2, text="/aiuto"))
    client = Files(RuntimeError())
    drafts = DraftRepository(app.state.engine)
    assert handle_commands(client, inbound, drafts, TripRepository(app.state.engine), NOW) == 2
    assert inbound.pending() == []
    assert client.sent[0] == COMMAND_FAILED


def test_retry_puts_a_failed_message_back_with_fresh_tries(app: FastAPI, ctx: ParseContext) -> None:
    inbound = store(app, message(1, text="BOOM 12"))
    for _ in range(3):
        run(app, ctx, inbound, [])
    [failed] = inbound.failed()
    assert failed.id is not None
    inbound.retry(failed.id)
    [back] = inbound.pending()
    assert (back.attempts, back.failed_at, back.error) == (0, None, None)
    for _ in range(3):
        run(app, ctx, inbound, [])
    inbound.dismiss(failed.id)
    assert inbound.failed() == [] and inbound.pending() == []
