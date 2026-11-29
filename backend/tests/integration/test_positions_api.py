"""Portafoglio's positions from the trades in the database (issue #100)."""

import datetime as dt
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session

from lodestar.adapters.db.tables import Trade

ETF: dict[str, Any] = {
    "isin": "IE00BK5BQT80",
    "name": "Vanguard FTSE All-World",
    "asset_class": "equity_etf",
    "bucket": "P4",
}
BOND: dict[str, Any] = {
    "isin": "IT0005494239",
    "name": "BTP 15/11/2032",
    "asset_class": "govt_bond",
    "bucket": "P3",
    "maturity": "2032-11-15",
}
MMF: dict[str, Any] = {
    "isin": "LU0290358497",
    "name": "Xtrackers EUR Overnight",
    "asset_class": "money_market_etf",
    "bucket": "P2",
}
YESTERDAY = (dt.date.today() - dt.timedelta(days=1)).isoformat()


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


def add(client: TestClient, body: dict[str, Any]) -> int:
    response = client.post("/api/instruments", json=body)
    assert response.status_code == 201, response.text
    instrument_id: int = response.json()["id"]
    return instrument_id


def trade(app: FastAPI, instrument_id: int, day: str, side: str, quantity: str, price: str) -> None:
    with Session(app.state.engine) as session:
        session.add(
            Trade(
                date=dt.date.fromisoformat(day),
                instrument_id=instrument_id,
                side=side,
                quantity=quantity,
                price=price,
                fees_cents=295,
                account="Fineco",
            )
        )
        session.commit()


def price(client: TestClient, instrument_id: int, day: str, value: str) -> None:
    response = client.post(
        f"/api/instruments/{instrument_id}/prices", json={"date": day, "price": value}
    )
    assert response.status_code == 201, response.text


def test_no_trades_no_positions(client: TestClient) -> None:
    add(client, ETF)  # on the watchlist: not a position
    assert client.get("/api/positions").json() == {
        "positions": [],
        "buckets": [],
        "total": {"cost": "0.00", "value": "0.00", "pnl": "0.00", "pnl_pct": None},
    }


def test_positions_with_value_pnl_and_totals(app: FastAPI, client: TestClient) -> None:
    etf, bond, mmf = add(client, ETF), add(client, BOND), add(client, MMF)
    trade(app, etf, "2026-07-05", "buy", "10", "100")
    trade(app, etf, "2026-08-05", "buy", "30", "120")
    trade(app, etf, "2026-09-05", "sell", "20", "150")
    trade(app, bond, "2026-10-29", "buy", "10000", "92.5")
    trade(app, mmf, "2026-07-29", "buy", "2", "150")
    trade(app, mmf, "2026-10-01", "sell", "2", "151")  # fully sold: no position
    price(client, etf, YESTERDAY, "130")
    price(client, bond, "2020-01-02", "94.12")  # over a week old

    body = client.get("/api/positions").json()
    assert body["positions"] == [
        {
            "instrument_id": bond,
            "name": "BTP 15/11/2032",
            "asset_class": "govt_bond",
            "bucket": "P3",
            "quantity": "10000",
            "average_price": "92.5000",
            "cost": "9250.00",
            "last_price": {"date": "2020-01-02", "price": "94.12", "stale": True},
            "value": "9412.00",
            "pnl": "162.00",
            "pnl_pct": "0.0175",
        },
        {
            "instrument_id": etf,
            "name": "Vanguard FTSE All-World",
            "asset_class": "equity_etf",
            "bucket": "P4",
            "quantity": "20",
            "average_price": "115.0000",
            "cost": "2300.00",
            "last_price": {"date": YESTERDAY, "price": "130", "stale": False},
            "value": "2600.00",
            "pnl": "300.00",
            "pnl_pct": "0.1304",
        },
    ]
    assert [(b["bucket"], b["value"]) for b in body["buckets"]] == [
        ("P3", "9412.00"),
        ("P4", "2600.00"),
    ]
    assert body["total"] == {
        "cost": "11550.00",
        "value": "12012.00",
        "pnl": "462.00",
        "pnl_pct": "0.0400",
    }


def test_an_unpriced_position_is_valued_at_cost(app: FastAPI, client: TestClient) -> None:
    bond = add(client, BOND)
    trade(app, bond, "2026-10-29", "buy", "5000", "95")
    [position] = client.get("/api/positions").json()["positions"]
    assert position["last_price"] is None
    assert (position["value"], position["pnl"], position["pnl_pct"]) == ("4750.00", None, None)
