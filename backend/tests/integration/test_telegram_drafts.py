from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from lodestar.adapters.db.drafts_repo import DraftRepository
from lodestar.adapters.db.inbound_repo import InboundRepository
from lodestar.adapters.telegram import Buttons, parse_update
from lodestar.config.catalog import catalog_of
from lodestar.domain.ledger import LineInput
from lodestar.domain.review_notes import encode, note
from lodestar.jobs.telegram_drafts import handle_callbacks, notify_drafts

USER = 42


class FakeClient:
    def __init__(self, fail_sends: int = 0) -> None:
        self.sent: list[tuple[int, str, Buttons | None]] = []
        self.edited: list[tuple[int, int, str]] = []
        self.answered: list[tuple[str, str]] = []
        self.fail_sends = fail_sends

    def get_updates(self, offset: int | None, timeout: int) -> list[dict[str, Any]]:
        return []

    def send_message(self, chat_id: int, text: str, buttons: Buttons | None = None) -> int:
        if self.fail_sends:
            self.fail_sends -= 1
            raise ConnectionError("telegram is down")
        self.sent.append((chat_id, text, buttons))
        return 500 + len(self.sent)

    def edit_message_text(self, chat_id: int, message_id: int, text: str) -> None:
        self.edited.append((chat_id, message_id, text))

    def answer_callback_query(self, callback_id: str, text: str) -> None:
        self.answered.append((callback_id, text))


def pizza(amount: str = "30.50", category: str = "🍝 Ristoranti") -> LineInput:
    return LineInput(
        date=date(2026, 1, 3),
        amount=Decimal(amount),
        from_account="Banca Aurora",
        to_account=None,
        category=category,
        subcategory="Pizzeria",
        note="Zi Nenè",
        tag=None,
        exclude_from_stats=False,
    )


def press(inbound: InboundRepository, update_id: int, data: str, message_id: int = 501) -> None:
    raw = {
        "update_id": update_id,
        "callback_query": {
            "id": f"cb{update_id}",
            "from": {"id": USER},
            "data": data,
            "message": {"message_id": message_id, "chat": {"id": USER}, "date": 1773516600},
        },
    }
    parsed = parse_update(raw)
    assert parsed is not None
    inbound.add(parsed, raw, parsed.sent_at)


@pytest.fixture
def drafts(app: FastAPI) -> DraftRepository:
    return DraftRepository(app.state.engine)


@pytest.fixture
def inbound(app: FastAPI) -> InboundRepository:
    return InboundRepository(app.state.engine)


def handle(app: FastAPI, client: FakeClient, inbound: InboundRepository) -> list[str]:
    synced: list[str] = []
    handle_callbacks(
        client,
        inbound,
        DraftRepository(app.state.engine),
        catalog_of(app.state.config),
        on_approved=lambda: synced.append("sync"),
    )
    return synced


def test_a_new_telegram_draft_is_sent_once_with_buttons(drafts: DraftRepository) -> None:
    draft = drafts.create([pizza()], "telegram", "zi nenè 30,50").draft
    client = FakeClient()
    assert notify_drafts(client, drafts, USER) == 1
    [(chat, text, buttons)] = client.sent
    assert chat == USER
    assert f"Bozza #{draft.id}" in text
    assert "€ 30,50" in text and "🍝 Ristoranti / Pizzeria" in text and "03/01/2026" in text
    tag = f"{draft.id}:1"  # with its version (#255)
    assert buttons == [("✅ Approva", f"approve:{tag}"), ("❌ Rifiuta", f"reject:{tag}")]
    assert notify_drafts(client, drafts, USER) == 0  # already sent


def test_the_sent_message_finds_its_draft(drafts: DraftRepository) -> None:
    draft = drafts.create([pizza()], "telegram", "pizza").draft
    notify_drafts(FakeClient(), drafts, USER)  # sent as message 501
    found = drafts.by_telegram_message(501)
    assert found is not None and found.draft.id == draft.id
    assert found.versions[-1].telegram_message_id == 501
    assert drafts.by_telegram_message(999) is None


def test_review_notes_and_drafts_from_other_sources(drafts: DraftRepository) -> None:
    drafts.create([pizza()], "telegram", "pizza", review_note="line 1: amount 30.50 is odd")
    drafts.create([pizza()], "bank_xlsx", None)  # imports are reviewed in the Inbox
    client = FakeClient()
    assert notify_drafts(client, drafts, USER) == 1
    assert "⚠️ line 1: amount 30.50 is odd" in client.sent[0][1]


def test_review_notes_reach_the_chat_in_italian(drafts: DraftRepository) -> None:
    """#209: the bot writes each note in Italian, with Italian amounts and dates."""
    notes = [note("amount_not_written", line=1, amount="30.50"), note("model_down")]
    drafts.create([pizza()], "telegram", "pizza", review_note=encode(notes))
    client = FakeClient()
    assert notify_drafts(client, drafts, USER) == 1
    text = client.sent[0][1]
    assert "⚠️ Riga 1: l'importo 30,50 € non è scritto nel messaggio." in text
    assert "⚠️ Il modello non risponde" in text


def test_a_failed_send_is_retried_on_the_next_tick(drafts: DraftRepository) -> None:
    drafts.create([pizza()], "telegram", "pizza")
    client = FakeClient(fail_sends=1)
    assert notify_drafts(client, drafts, USER) == 0
    assert notify_drafts(client, drafts, USER) == 1


def test_approve_writes_the_ledger_and_updates_the_message(
    app: FastAPI, drafts: DraftRepository, inbound: InboundRepository
) -> None:
    draft_id = drafts.create([pizza()], "telegram", "pizza").draft.id
    press(inbound, 1, f"approve:{draft_id}", message_id=501)
    client = FakeClient()
    assert handle(app, client, inbound) == ["sync"]  # the parser learns from it
    assert drafts.get(draft_id).draft.status == "approved"
    assert TestClient(app).get("/api/transactions").json()["total"] == 1
    assert client.answered == [("cb1", "✅ Approvata")]
    [(chat, message_id, text)] = client.edited
    assert (chat, message_id) == (USER, 501) and text.startswith("✅ Approvata")
    assert inbound.pending() == []


def test_reject_updates_the_message(
    app: FastAPI, drafts: DraftRepository, inbound: InboundRepository
) -> None:
    draft_id = drafts.create([pizza()], "telegram", "pizza").draft.id
    press(inbound, 1, f"reject:{draft_id}")
    client = FakeClient()
    assert handle(app, client, inbound) == []
    assert drafts.get(draft_id).draft.status == "rejected"
    assert client.edited[0][2].startswith("❌ Rifiutata")


def test_a_draft_approved_in_the_inbox_is_not_approved_twice(
    app: FastAPI, drafts: DraftRepository, inbound: InboundRepository
) -> None:
    draft_id = drafts.create([pizza()], "telegram", "pizza").draft.id
    api = TestClient(app)
    assert api.post(f"/api/drafts/{draft_id}/approve").status_code == 200
    press(inbound, 1, f"approve:{draft_id}")
    client = FakeClient()
    assert handle(app, client, inbound) == []
    assert api.get("/api/transactions").json()["total"] == 1
    assert client.answered == [("cb1", "Bozza già approvata")]
    assert client.edited[0][2].startswith("✅ Approvata")
    assert inbound.pending() == []


def test_a_draft_with_errors_stays_pending_with_its_buttons(
    app: FastAPI, drafts: DraftRepository, inbound: InboundRepository
) -> None:
    draft_id = drafts.create([pizza(category="Pizza")], "telegram", "pizza").draft.id
    press(inbound, 1, f"approve:{draft_id}")
    client = FakeClient()
    assert handle(app, client, inbound) == []
    assert drafts.get(draft_id).draft.status == "pending"
    assert client.answered == [("cb1", "Questa bozza ha errori: correggila nell'Inbox")]
    assert client.edited == []
    assert TestClient(app).get("/api/transactions").json()["total"] == 0


def test_unknown_buttons_and_missing_drafts_are_answered_and_dropped(
    app: FastAPI, inbound: InboundRepository
) -> None:
    press(inbound, 1, "boh")
    press(inbound, 2, "approve:999")
    client = FakeClient()
    handle(app, client, inbound)
    assert [text for _, text in client.answered] == [
        "Comando non riconosciuto",
        "Bozza non trovata",
    ]
    assert inbound.pending() == []


def test_text_messages_are_left_to_the_parser(app: FastAPI, inbound: InboundRepository) -> None:
    raw = {
        "update_id": 1,
        "message": {
            "message_id": 1,
            "from": {"id": USER},
            "chat": {"id": USER},
            "date": 1,
            "text": "pizza 5",
        },
    }
    parsed = parse_update(raw)
    assert parsed is not None
    inbound.add(parsed, raw, parsed.sent_at)
    handle(app, FakeClient(), inbound)
    assert len(inbound.pending()) == 1


def test_drafts_from_before_the_buttons_are_not_sent(tmp_path: Any) -> None:
    import sqlite3
    from contextlib import closing

    from lodestar.adapters.db.engine import downgrade_to, make_engine, migrate

    db = tmp_path / "lodestar.db"
    migrate(db)
    DraftRepository(make_engine(db)).create([pizza()], "telegram", "pizza")
    downgrade_to(db, "0015")  # 0016: trades' own lines
    with closing(sqlite3.connect(db)) as conn:  # the database as it was before migration 0006
        conn.execute("ALTER TABLE drafts DROP COLUMN telegram_sent_at")
        conn.execute("ALTER TABLE drafts DROP COLUMN telegram_closed_at")
        conn.execute("DROP TABLE trips")
        conn.execute("DROP INDEX ix_draft_versions_telegram_message_id")
        conn.execute("ALTER TABLE draft_versions DROP COLUMN telegram_message_id")
        conn.execute("ALTER TABLE transactions DROP COLUMN updated_at")
        conn.execute("DROP TABLE prices")
        conn.execute("ALTER TABLE instruments DROP COLUMN price_symbol")
        conn.execute("UPDATE alembic_version SET version_num = '0005'")
        conn.commit()
    migrate(db)
    assert notify_drafts(FakeClient(), DraftRepository(make_engine(db)), USER) == 0
