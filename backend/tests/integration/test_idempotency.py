"""Saving a movement or a trade twice (a lost response, then a retry) creates one row (#261)."""

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from lodestar.adapters.db.idempotency_repo import once

MOVEMENT = {
    "date": "2026-03-14",
    "amount": "12.50",
    "from_account": "Banca Aurora",
    "category": "🍝 Ristoranti",
    "subcategory": "Pizzeria",
    "note": "Pizza con Paolo",
}


def movements(client: TestClient) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = client.get("/api/transactions?q=Paolo").json()["items"]
    return items


def test_the_same_key_twice_saves_one_movement_and_answers_the_same(app: FastAPI) -> None:
    client = TestClient(app)
    first = client.post("/api/transactions", json=MOVEMENT, headers={"Idempotency-Key": "k-1"})
    again = client.post("/api/transactions", json=MOVEMENT, headers={"Idempotency-Key": "k-1"})
    assert first.status_code == again.status_code == 201
    assert first.json() == again.json()
    assert len(movements(client)) == 1


def test_a_different_key_or_none_saves_again(app: FastAPI) -> None:
    client = TestClient(app)
    client.post("/api/transactions", json=MOVEMENT, headers={"Idempotency-Key": "k-1"})
    client.post("/api/transactions", json=MOVEMENT, headers={"Idempotency-Key": "k-2"})
    client.post("/api/transactions", json=MOVEMENT)
    assert len(movements(client)) == 3


def test_a_refused_save_keeps_nothing_so_the_retry_tries_again(app: FastAPI) -> None:
    client = TestClient(app)
    bad = MOVEMENT | {"category": "Nessuna"}
    assert client.post("/api/transactions", json=bad,
                       headers={"Idempotency-Key": "k-1"}).status_code == 422  # fmt: skip
    good = client.post("/api/transactions", json=MOVEMENT, headers={"Idempotency-Key": "k-1"})
    assert good.status_code == 201 and len(movements(client)) == 1


def test_the_same_key_twice_saves_one_trade(app: FastAPI) -> None:
    client = TestClient(app)
    vwce = client.post("/api/instruments", json={"isin": "IE00BK5BQT80", "name": "VWCE",
                       "asset_class": "equity_etf", "bucket": "P4"}).json()["id"]  # fmt: skip
    trade = {"date": "2026-11-03", "instrument_id": vwce, "side": "buy", "quantity": "2",
             "price": "120"}  # fmt: skip
    first = client.post("/api/trades", json=trade, headers={"Idempotency-Key": "t-1"})
    again = client.post("/api/trades", json=trade, headers={"Idempotency-Key": "t-1"})
    assert first.status_code == again.status_code == 201, first.text
    assert first.json()["id"] == again.json()["id"]
    assert len(client.get("/api/trades").json()) == 1


class Answer(BaseModel):
    n: int


def test_a_key_is_kept_24_hours(app: FastAPI) -> None:
    engine = app.state.engine
    calls = iter(range(1, 10))
    t0 = datetime(2026, 12, 23, 10, tzinfo=UTC)

    def save() -> Answer:
        return Answer(n=next(calls))

    assert once(engine, "x", "k", Answer, save, now=t0).n == 1
    assert once(engine, "x", "k", Answer, save, now=t0 + timedelta(hours=23)).n == 1
    assert once(engine, "x", "k", Answer, save, now=t0 + timedelta(hours=25)).n == 2
