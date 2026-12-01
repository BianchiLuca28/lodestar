"""The bond calendar from the instruments and trades in the database (issue #103)."""

import datetime as dt
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session

from lodestar.adapters.db.tables import Trade
from lodestar.api.instruments import get_today

URL = "/api/bonds/calendar"
TODAY = dt.date(2026, 12, 1)

BTP: dict[str, Any] = {
    "isin": "IT0005494239",
    "name": "BTP 15/11/2031",
    "asset_class": "govt_bond",
    "bucket": "P3",
    "maturity": "2031-11-15",
    "coupon_kind": "fixed",
    "coupon_rate": "0.0315",
    "coupon_dates": ["05-15", "11-15"],
}
BUND: dict[str, Any] = {
    "isin": "DE0001102580",
    "name": "Germany 15/02/2032",
    "asset_class": "govt_bond",
    "bucket": "P3",
    "maturity": "2032-02-15",
    "coupon_kind": "zero",
}
TO_COMPLETE: dict[str, Any] = {
    "isin": "IT0005436693",
    "name": "BTP 01/08/2026",
    "asset_class": "govt_bond",
    "bucket": "P3",
    "maturity": "2026-08-01",
}
ETF: dict[str, Any] = {
    "isin": "IE00BK5BQT80",
    "name": "Vanguard FTSE All-World",
    "asset_class": "equity_etf",
    "bucket": "P4",
}


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    app.dependency_overrides[get_today] = lambda: TODAY
    return TestClient(app)


def add(client: TestClient, body: dict[str, Any]) -> int:
    response = client.post("/api/instruments", json=body)
    assert response.status_code == 201, response.text
    instrument_id: int = response.json()["id"]
    return instrument_id


def buy(app: FastAPI, instrument_id: int, nominal: str, account: str = "Fineco") -> None:
    with Session(app.state.engine) as session:
        session.add(
            Trade(
                date=dt.date(2026, 7, 29),
                instrument_id=instrument_id,
                side="buy",
                quantity=nominal,
                price="97",
                account=account,
            )
        )
        session.commit()


def test_without_bonds_the_calendar_is_empty(client: TestClient) -> None:
    assert client.get(URL).json() == {
        "coupons": [],
        "maturities": [],
        "incomplete": [],
        "gross_total": "0",
        "net_total": "0",
    }


def test_the_calendar_of_the_bonds_held(app: FastAPI, client: TestClient) -> None:
    btp, bund, old = add(client, BTP), add(client, BUND), add(client, TO_COMPLETE)
    buy(app, btp, "10000")
    buy(app, bund, "2000")
    buy(app, old, "1000", "Banca Aurora")
    buy(app, add(client, ETF), "3")  # not a bond: left out
    add(client, BTP | {"isin": "IT0005494247", "name": "BTP non posseduto"})  # not held

    body = client.get(URL).json()
    assert body["coupons"] == [
        {
            "date": "2027-05-15",
            "instrument_id": btp,
            "name": "BTP 15/11/2031",
            "nominal": "10000",
            "rate": "0.0315",
            "gross": "157.50",
            "net": "137.81",
        },
        {
            "date": "2027-11-15",
            "instrument_id": btp,
            "name": "BTP 15/11/2031",
            "nominal": "10000",
            "rate": "0.0315",
            "gross": "157.50",
            "net": "137.81",
        },
    ]
    assert (body["gross_total"], body["net_total"]) == ("315.00", "275.62")
    assert [(m["name"], m["days_left"], m["matured"]) for m in body["maturities"]] == [
        ("BTP 01/08/2026", -122, True),
        ("BTP 15/11/2031", 1810, False),
        ("Germany 15/02/2032", 1902, False),
    ]
    assert body["maturities"][0]["holdings"] == [{"account": "Banca Aurora", "nominal": "1000"}]
    assert body["incomplete"] == [{"instrument_id": old, "name": "BTP 01/08/2026"}]
