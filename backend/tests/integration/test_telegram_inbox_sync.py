"""The Telegram chat follows what the user does in the Inbox (issue #81, ADR 0022)."""

from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from lodestar.adapters.db.drafts_repo import DraftRepository
from lodestar.adapters.db.engine import downgrade_to
from lodestar.adapters.db.inbound_repo import InboundRepository
from lodestar.adapters.telegram import Buttons, parse_update
from lodestar.config.catalog import catalog_of
from lodestar.domain.ledger import LineInput
from lodestar.jobs.telegram_drafts import close_decided, handle_callbacks, notify_drafts

USER = 42


class FakeClient:
    def __init__(self, fail_edits: int = 0) -> None:
        self.sent: list[tuple[int, str, Buttons | None]] = []
        self.edited: list[tuple[int, int, str]] = []
        self.fail_edits = fail_edits

    def get_updates(self, offset: int | None, timeout: int) -> list[dict[str, Any]]:
        return []

    def send_message(self, chat_id: int, text: str, buttons: Buttons | None = None) -> int:
        self.sent.append((chat_id, text, buttons))
        return 500 + len(self.sent)

    def edit_message_text(self, chat_id: int, message_id: int, text: str) -> None:
        if self.fail_edits:
            self.fail_edits -= 1
            raise ConnectionError("telegram is down")
        self.edited.append((chat_id, message_id, text))

    def answer_callback_query(self, callback_id: str, text: str) -> None:
        pass


def pizza(amount: str = "30.50") -> LineInput:
    return LineInput(
        date=date(2026, 1, 3),
        amount=Decimal(amount),
        from_account="Banca Aurora",
        to_account=None,
        category="🍝 Ristoranti",
        subcategory="Pizzeria",
        note="Zi Nenè",
        tag=None,
        exclude_from_stats=False,
    )


def line_json(amount: str) -> dict[str, Any]:
    return {
        "date": "2026-01-03",
        "amount": amount,
        "from_account": "Banca Aurora",
        "to_account": None,
        "category": "🍝 Ristoranti",
        "subcategory": "Pizzeria",
        "note": "Zi Nenè",
        "tag": None,
        "exclude_from_stats": False,
    }


@pytest.fixture
def drafts(app: FastAPI) -> DraftRepository:
    return DraftRepository(app.state.engine)


def sent_draft(drafts: DraftRepository, client: FakeClient) -> int:
    """A Telegram draft already in the chat as message 501."""
    draft_id = drafts.create([pizza()], "telegram", "pizza").draft.id
    assert draft_id is not None
    notify_drafts(client, drafts, USER)
    return draft_id


@pytest.mark.parametrize(
    ("action", "shown"),
    [("approve", "✅ Approvata (dall'app)"), ("reject", "❌ Rifiutata (dall'app)")],
)
def test_a_decision_in_the_inbox_updates_the_message_once(
    app: FastAPI, drafts: DraftRepository, action: str, shown: str
) -> None:
    client = FakeClient()
    draft_id = sent_draft(drafts, client)
    assert TestClient(app).post(f"/api/drafts/{draft_id}/{action}").status_code == 200

    assert close_decided(client, drafts, USER) == 1
    [(chat, message_id, text)] = client.edited
    assert (chat, message_id) == (USER, 501)
    assert text.startswith(shown) and "Zi Nenè" in text
    assert close_decided(client, drafts, USER) == 0  # once per draft
    assert len(client.edited) == 1


def test_a_failed_edit_is_retried_on_the_next_cycle(app: FastAPI, drafts: DraftRepository) -> None:
    client = FakeClient(fail_edits=1)
    draft_id = sent_draft(drafts, client)
    TestClient(app).post(f"/api/drafts/{draft_id}/approve")
    assert close_decided(client, drafts, USER) == 0
    assert close_decided(client, drafts, USER) == 1


def test_a_decision_made_in_the_chat_is_not_edited_again(
    app: FastAPI, drafts: DraftRepository
) -> None:
    client = FakeClient()
    draft_id = sent_draft(drafts, client)
    raw = {
        "update_id": 1,
        "callback_query": {
            "id": "cb1",
            "from": {"id": USER},
            "data": f"approve:{draft_id}",
            "message": {"message_id": 501, "chat": {"id": USER}, "date": 1773516600},
        },
    }
    parsed = parse_update(raw)
    assert parsed is not None
    inbound = InboundRepository(app.state.engine)
    inbound.add(parsed, raw, parsed.sent_at)
    handle_callbacks(client, inbound, drafts, catalog_of(app.state.config))
    assert len(client.edited) == 1  # the press shows the outcome itself
    assert close_decided(client, drafts, USER) == 0


def test_drafts_never_sent_to_the_chat_are_left_alone(
    app: FastAPI, drafts: DraftRepository
) -> None:
    imported = drafts.create([pizza()], "bank_xlsx", None).draft.id
    TestClient(app).post(f"/api/drafts/{imported}/reject")
    assert close_decided(FakeClient(), drafts, USER) == 0


def test_an_edit_in_the_inbox_sends_the_new_version(app: FastAPI, drafts: DraftRepository) -> None:
    client = FakeClient()
    draft_id = sent_draft(drafts, client)
    response = TestClient(app).put(
        f"/api/drafts/{draft_id}/lines", json={"lines": [line_json("12.00")]}
    )
    assert response.status_code == 200

    assert notify_drafts(client, drafts, USER) == 1
    _, text, buttons = client.sent[-1]
    assert f"Bozza #{draft_id} (v2)" in text and "€ 12,00" in text
    assert buttons is not None
    [(_, message_id, old)] = client.edited
    assert message_id == 501 and old.startswith("✏️ Sostituita dalla v2")


def test_an_edit_of_an_imported_draft_is_not_sent(app: FastAPI, drafts: DraftRepository) -> None:
    imported = drafts.create([pizza()], "bank_xlsx", None).draft.id
    TestClient(app).put(f"/api/drafts/{imported}/lines", json={"lines": [line_json("12.00")]})
    assert notify_drafts(FakeClient(), drafts, USER) == 0


def test_drafts_decided_before_the_change_are_not_edited(tmp_path: Any) -> None:
    import sqlite3
    from contextlib import closing

    from lodestar.adapters.db.engine import make_engine, migrate

    db = tmp_path / "lodestar.db"
    migrate(db)
    old = DraftRepository(make_engine(db))
    client = FakeClient()
    draft_id = sent_draft(old, client)
    old.reject(draft_id)  # decided in the Inbox, before migration 0009
    downgrade_to(db, "0015")  # 0016: trades' own lines
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("ALTER TABLE drafts DROP COLUMN telegram_closed_at")
        conn.execute("ALTER TABLE trips DROP COLUMN announced_at")
        conn.execute("ALTER TABLE transactions DROP COLUMN updated_at")
        conn.execute("DROP TABLE prices")
        conn.execute("ALTER TABLE instruments DROP COLUMN price_symbol")
        conn.execute("UPDATE alembic_version SET version_num = '0008'")
        conn.commit()
    migrate(db)
    assert close_decided(client, DraftRepository(make_engine(db)), USER) == 0
    assert client.edited == []
