"""Portafoglio's buckets against their target, from the ledger and the trades (issue #101)."""

import datetime as dt
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session

from lodestar.adapters.db.tables import Trade
from lodestar.api.instruments import get_today

TODAY = dt.date(2026, 11, 29)


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    app.dependency_overrides[get_today] = lambda: TODAY
    return TestClient(app)


def line(client: TestClient, **kw: Any) -> None:
    body = {
        "date": "2026-10-05",
        "amount": "1200.00",
        "from_account": "Banca Aurora",
        "category": "🏡 Affitto",
        "subcategory": "Canone",
    } | kw
    response = client.post("/api/transactions", json=body)
    assert response.status_code == 201, response.text


def salary(client: TestClient, amount: str, account: str) -> None:
    line(
        client,
        date="2026-10-01",
        amount=amount,
        from_account=None,
        to_account=account,
        category="💰 Stipendio",
        subcategory="Mensilità",
    )


def instrument(client: TestClient, **body: Any) -> int:
    response = client.post("/api/instruments", json=body)
    assert response.status_code == 201, response.text
    instrument_id: int = response.json()["id"]
    return instrument_id


def buy(app: FastAPI, instrument_id: int, quantity: str, price: str) -> None:
    with Session(app.state.engine) as session:
        session.add(
            Trade(
                date=dt.date(2026, 10, 29),
                instrument_id=instrument_id,
                side="buy",
                quantity=quantity,
                price=price,
                account="Broker Orsa",
            )
        )
        session.commit()


def test_each_bucket_against_its_target(app: FastAPI, client: TestClient) -> None:
    salary(client, "3000.00", "Banca Aurora")
    line(client)  # rent: 1200 a month of spending, the only complete month
    salary(client, "1000.00", "Libretto Postale")
    xeon = instrument(
        client, isin="LU0290358497", name="Xtrackers EUR Overnight",
        asset_class="money_market_etf", bucket="P2",
    )  # fmt: skip
    btp = instrument(
        client, isin="IT0005494239", name="BTP 15/11/2032", asset_class="govt_bond",
        bucket="P3", maturity="2032-11-15",
    )  # fmt: skip
    buy(app, xeon, "10", "150")  # no price: at cost, 1500
    buy(app, btp, "2000", "95")
    client.post(f"/api/instruments/{btp}/prices", json={"date": "2026-11-27", "price": "96"})

    body = client.get("/api/buckets").json()
    assert body["date"] == "2026-11-29"
    p1, p2, p3, p4 = body["buckets"]

    assert (p1["id"], p1["name"], p1["value"], p1["status"]) == ("P1", "Liquidità", "1800.00", "ok")
    assert p1["target"] == {
        "kind": "range",
        "min": "1200",
        "max": "2800",
        "aim": None,
        "months": None,
        "amount": None,
    }

    assert (p2["cash"], p2["investments"], p2["value"]) == ("1000.00", "1500.00", "2500.00")
    assert (p2["monthly_spending"], p2["needed"], p2["months_covered"]) == (
        "1200.00",
        "7200.00",
        "2.1",
    )
    assert p2["status"] == "below"

    assert (p3["value"], p3["status"], p3["progress"]) == ("1920.00", "ok", "0.0873")
    assert (p3["projected"], p3["warning_below"]) == ("2239.13", "2000")
    assert p3["next_point"] == {"date": "2026-12-31", "value": "2500"}

    assert (p4["value"], p4["target"], p4["status"]) == ("0.00", None, None)

    # each pillar's share of the total (#120): P4 is worth nothing, so it has none
    assert [b["share"] for b in (p1, p2, p3, p4)] == ["0.2894", "0.4019", "0.3087", None]


def test_with_an_empty_ledger_nothing_to_compare_for_p2(client: TestClient) -> None:
    p1, p2, _, _ = client.get("/api/buckets").json()["buckets"]
    assert (p1["value"], p1["status"]) == ("0.00", "below")
    assert (p2["status"], p2["monthly_spending"]) == (None, None)
    assert {b["share"] for b in client.get("/api/buckets").json()["buckets"]} == {None}


def test_each_bucket_has_its_planned_monthly_contribution(client: TestClient) -> None:
    buckets = client.get("/api/buckets").json()["buckets"]
    assert {b["id"]: b["monthly_contribution"] for b in buckets} == {
        "P1": "0.00",
        "P2": "0.00",
        "P3": "350.00",
        "P4": "300.00",
    }
