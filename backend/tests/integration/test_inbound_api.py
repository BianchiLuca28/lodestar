"""The Inbox's list of Telegram messages the app gave up reading (#252)."""

from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from lodestar.adapters.db.inbound_repo import InboundRepository
from lodestar.adapters.telegram import parse_update

NOW = datetime(2026, 3, 14, 19, 30, tzinfo=UTC)


def message(update_id: int, **body: Any) -> dict[str, Any]:
    msg = {"message_id": update_id, "from": {"id": 42}, "chat": {"id": 42}, "date": 1773516600}
    return {"update_id": update_id, "message": msg | body}


@pytest.fixture
def inbound(app: FastAPI) -> InboundRepository:
    repo = InboundRepository(app.state.engine)
    for raw in (message(1, text="BOOM 12"), message(2, photo=[{"file_id": "x"}], caption="bar")):
        parsed = parse_update(raw)
        assert parsed is not None
        repo.add(parsed, raw, NOW)
    for row in repo.pending():
        assert row.id is not None
        repo.give_up(row.id, "ValueError: the model choked on it", NOW)
    return repo


def test_failed_messages_are_listed_newest_first(app: FastAPI, inbound: InboundRepository) -> None:
    body = TestClient(app).get("/api/inbound/failed").json()
    assert [(m["kind"], m["text"]) for m in body] == [("photo", "bar"), ("text", "BOOM 12")]
    assert body[0]["error"] == "ValueError: the model choked on it"
    assert body[0]["failed_at"].startswith("2026-03-14T19:30")


def test_retry_puts_the_message_back_in_the_queue(app: FastAPI, inbound: InboundRepository) -> None:
    client = TestClient(app)
    [_, text] = client.get("/api/inbound/failed").json()
    assert client.post(f"/api/inbound/{text['id']}/retry").status_code == 204
    assert [m.text for m in inbound.pending()] == ["BOOM 12"]
    assert len(client.get("/api/inbound/failed").json()) == 1
    assert client.post(f"/api/inbound/{text['id']}/retry").status_code == 409  # not failed now


def test_dismiss_takes_it_off_the_list(app: FastAPI, inbound: InboundRepository) -> None:
    client = TestClient(app)
    [photo, _] = client.get("/api/inbound/failed").json()
    assert client.post(f"/api/inbound/{photo['id']}/dismiss").status_code == 204
    assert [m["text"] for m in client.get("/api/inbound/failed").json()] == ["BOOM 12"]
    assert inbound.pending() == []  # still handled


def test_an_unknown_message_is_404(app: FastAPI) -> None:
    assert TestClient(app).post("/api/inbound/999/retry").status_code == 404
