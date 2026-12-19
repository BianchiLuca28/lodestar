"""A reply to a draft on Telegram corrects it (design §6.1 step 6, issue #51)."""

import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from lodestar.adapters.db.drafts_repo import DraftRepository
from lodestar.adapters.db.inbound_repo import InboundRepository
from lodestar.adapters.telegram import Buttons, parse_update
from lodestar.ai.graphs.parse_message import ParseContext
from lodestar.config.loader import load_config
from lodestar.jobs.parse_inbound import parse_pending
from lodestar.jobs.telegram_drafts import answer_replies_to_decided, notify_drafts

EXAMPLE = Path(__file__).parents[3] / "config.example"
USER = 42
FRIDAY = 1773430200  # 2026-03-13 19:30 UTC
SATURDAY = FRIDAY + 86400


class FakeClient:
    def __init__(self) -> None:
        self.sent: list[tuple[int, str, Buttons | None]] = []
        self.edited: list[tuple[int, int, str]] = []

    def get_updates(self, offset: int | None, timeout: int) -> list[dict[str, Any]]:
        return []

    def send_message(self, chat_id: int, text: str, buttons: Buttons | None = None) -> int:
        self.sent.append((chat_id, text, buttons))
        return 500 + len(self.sent)

    def edit_message_text(self, chat_id: int, message_id: int, text: str) -> None:
        self.edited.append((chat_id, message_id, text))

    def answer_callback_query(self, callback_id: str, text: str) -> None:
        pass


def answer(**kw: Any) -> str:
    line = {
        "date_text": None,
        "amount": "50.00",
        "from_account": "Banca Aurora",
        "to_account": None,
        "category": "🍝 Ristoranti",
        "subcategory": "Pizzeria",
        "note": "Zi Nenè",
        "tag": None,
    }
    return json.dumps({"lines": [line | kw]})


class Recording(GenericFakeChatModel):
    prompts: list[str] = []

    def invoke(self, input: Any, *args: Any, **kwargs: Any) -> Any:  # noqa: A002
        self.prompts.append(str(list(input)[-1].content))
        return super().invoke(input, *args, **kwargs)


def model(*answers: str) -> Recording:
    return Recording(messages=iter([AIMessage(content=a) for a in answers]), prompts=[])


@pytest.fixture
def ctx() -> ParseContext:
    return ParseContext.from_config(load_config(EXAMPLE))


@pytest.fixture
def inbound(app: FastAPI) -> InboundRepository:
    return InboundRepository(app.state.engine)


@pytest.fixture
def drafts(app: FastAPI) -> DraftRepository:
    return DraftRepository(app.state.engine)


def say(
    inbound: InboundRepository, update_id: int, text: str, reply_to: int | None = None, at: int = 0
) -> None:
    message: dict[str, Any] = {
        "message_id": update_id,
        "from": {"id": USER},
        "chat": {"id": USER},
        "date": at or SATURDAY,
        "text": text,
    }
    if reply_to is not None:
        message["reply_to_message"] = {"message_id": reply_to}
    raw = {"update_id": update_id, "message": message}
    parsed = parse_update(raw)
    assert parsed is not None
    inbound.add(parsed, raw, parsed.sent_at)


def drafted(
    ctx: ParseContext, inbound: InboundRepository, drafts: DraftRepository, client: FakeClient
) -> int:
    """A first draft from "ieri zi nenè 50", sent to the chat as message 501."""
    say(inbound, 1, "ieri zi nenè 50", at=FRIDAY)
    parse_pending(model(answer(date_text="ieri")), ctx, inbound, drafts)
    notify_drafts(client, drafts, USER)
    [stored] = drafts.by_status("pending")
    assert stored.draft.id is not None
    return stored.draft.id


def test_a_reply_makes_a_new_version_of_the_same_draft(
    ctx: ParseContext, inbound: InboundRepository, drafts: DraftRepository
) -> None:
    client = FakeClient()
    draft_id = drafted(ctx, inbound, drafts, client)
    say(inbound, 2, "no, era contanti", reply_to=501)
    fixed = model(answer(date_text="12/03/2026", from_account="Contanti"))

    assert parse_pending(fixed, ctx, inbound, drafts) == 1

    assert "ieri zi nenè 50" in fixed.prompts[0] and "no, era contanti" in fixed.prompts[0]
    assert inbound.pending() == []
    [stored] = drafts.by_status(None)  # no second draft
    assert stored.draft.id == draft_id and stored.draft.version == 2
    assert [v.author for v in stored.versions] == ["ai", "ai"]
    assert stored.versions[0].lines[0].from_account == "Banca Aurora"  # v1 is kept
    assert stored.lines[0].from_account == "Contanti"
    assert stored.lines[0].date == date(2026, 3, 12)


def test_the_new_version_is_sent_with_buttons_and_the_old_message_says_so(
    ctx: ParseContext, inbound: InboundRepository, drafts: DraftRepository
) -> None:
    client = FakeClient()
    draft_id = drafted(ctx, inbound, drafts, client)
    say(inbound, 2, "no, era contanti", reply_to=501)
    parse_pending(model(answer(from_account="Contanti")), ctx, inbound, drafts)

    assert notify_drafts(client, drafts, USER) == 1

    _, text, buttons = client.sent[-1]
    assert f"Bozza #{draft_id} (v2)" in text and "Contanti" in text
    tag = f"{draft_id}:2"  # the new version's buttons (#255)
    assert buttons == [("✅ Approva", f"approve:{tag}"), ("❌ Rifiuta", f"reject:{tag}")]
    [(chat, message_id, old)] = client.edited
    assert (chat, message_id) == (USER, 501)
    assert old.startswith("✏️ Sostituita dalla v2") and "Banca Aurora" in old


def test_a_reply_to_an_older_version_still_corrects_the_draft(
    ctx: ParseContext, inbound: InboundRepository, drafts: DraftRepository
) -> None:
    client = FakeClient()
    draft_id = drafted(ctx, inbound, drafts, client)
    say(inbound, 2, "era contanti", reply_to=501)
    parse_pending(model(answer(from_account="Contanti")), ctx, inbound, drafts)
    notify_drafts(client, drafts, USER)  # v2 is message 502
    say(inbound, 3, "era 12", reply_to=501)
    parse_pending(model(answer(amount="12.00", from_account="Contanti")), ctx, inbound, drafts)
    notify_drafts(client, drafts, USER)

    stored = drafts.get(draft_id)
    assert stored.draft.version == 3 and str(stored.lines[0].amount) == "12.00"
    assert client.edited[-1][1] == 502  # the message with the buttons loses them


def test_a_correction_with_errors_keeps_a_review_note(
    ctx: ParseContext, inbound: InboundRepository, drafts: DraftRepository
) -> None:
    client = FakeClient()
    draft_id = drafted(ctx, inbound, drafts, client)
    say(inbound, 2, "era una pizzeria", reply_to=501)
    bad = answer(category="Pizza")
    parse_pending(model(bad, bad), ctx, inbound, drafts)

    stored = drafts.get(draft_id)
    assert stored.draft.version == 2 and stored.draft.review_note is not None
    notify_drafts(client, drafts, USER)
    assert "⚠️" in client.sent[-1][1]


@pytest.mark.parametrize(
    ("decide", "reply"),
    [
        ("approve", "già approvata: correggila in Movimenti"),
        ("reject", "già rifiutata: mandala come nuovo messaggio"),
    ],
)
def test_a_reply_to_a_decided_draft_is_answered_and_not_parsed(
    app: FastAPI,
    ctx: ParseContext,
    inbound: InboundRepository,
    drafts: DraftRepository,
    decide: str,
    reply: str,
) -> None:
    from lodestar.config.catalog import catalog_of

    client = FakeClient()
    draft_id = drafted(ctx, inbound, drafts, client)
    if decide == "approve":
        drafts.approve(draft_id, catalog_of(app.state.config))
    else:
        drafts.reject(draft_id)
    say(inbound, 2, "era contanti", reply_to=501)

    assert answer_replies_to_decided(client, inbound, drafts) == 1

    assert client.sent[-1][:2] == (USER, f"Bozza #{draft_id} {reply}")
    assert inbound.pending() == []
    assert parse_pending(model(), ctx, inbound, drafts) == 0
    assert drafts.get(draft_id).draft.version == 1


def test_a_reply_to_any_other_message_is_a_new_expense(
    ctx: ParseContext, inbound: InboundRepository, drafts: DraftRepository
) -> None:
    client = FakeClient()
    drafted(ctx, inbound, drafts, client)
    say(inbound, 2, "caffè 1,20", reply_to=777)  # e.g. a reply to "📥 Ricevuto"
    assert answer_replies_to_decided(client, inbound, drafts) == 0
    parse_pending(model(answer(amount="1.20", note="caffè")), ctx, inbound, drafts)
    assert len(drafts.by_status("pending")) == 2


def test_dates_in_a_correction_count_from_the_original_message(
    ctx: ParseContext, inbound: InboundRepository, drafts: DraftRepository
) -> None:
    client = FakeClient()
    draft_id = drafted(ctx, inbound, drafts, client)  # sent on Friday
    say(inbound, 2, "era ieri", reply_to=501, at=SATURDAY + 3 * 86400)  # replied on Tuesday
    parse_pending(model(answer(date_text="ieri")), ctx, inbound, drafts)
    assert drafts.get(draft_id).lines[0].date == date(2026, 3, 12)
    assert datetime.fromtimestamp(FRIDAY, UTC).date() == date(2026, 3, 13)
