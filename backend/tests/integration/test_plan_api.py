"""Piano's next P3 order and the instrument policy (issue #166, ADR 0016)."""

import datetime as dt
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from lodestar.api.instruments import get_today

TODAY = dt.date(2026, 11, 20)


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    app.dependency_overrides[get_today] = lambda: TODAY
    return TestClient(app)


def post(client: TestClient, path: str, body: dict[str, Any]) -> dict[str, Any]:
    response = client.post(path, json=body)
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


def transfer(client: TestClient, day: str) -> None:
    post(client, "/api/transactions", {
        "date": day, "amount": "650.00", "from_account": "Banca Aurora",
        "to_account": "Broker Orsa", "category": "📊 Investimenti", "subcategory": "ETF",
    })  # fmt: skip


def test_the_next_order_alternates_from_the_last_one_with_the_p3_cash(client: TestClient) -> None:
    btp = post(client, "/api/instruments", {
        "isin": "IT0005494239", "name": "BTP 15/11/2032", "asset_class": "govt_bond",
        "bucket": "P3", "maturity": "2032-11-15",
    })["id"]  # fmt: skip
    post(client, "/api/trades", {
        "date": "2026-10-29", "instrument_id": btp, "side": "buy", "quantity": "1000",
        "price": "92.45", "fees": "2.95",
    })  # fmt: skip
    transfer(client, "2026-10-02")
    transfer(client, "2026-11-02")

    response = client.get("/api/plan/p3-order")
    assert response.status_code == 200, response.text
    order = response.json()
    # 2000 read on 30/09 + 2 × 350 (P3's share of 650) − 924.50 − 2.95 of the October order
    assert order["cash"] == "1772.55"
    assert (order["status"], order["due"]) == ("ok", "2027-01-31")
    assert order["reason"] == "alternation"  # the last order was Italian: now the Bund
    assert order["bond"] == {"country": "DE", "name": "Bund-15FB31", "isin": "DE0000000BB2",
                             "maturity": "2031-02-15", "lot": None}  # fmt: skip
    assert (order["price_known"], order["nominal"], order["cost"], order["remainder"]) == (
        False, "1772", "1772.00", "0.55"
    )  # fmt: skip

    rules = {r["kind"]: r for r in client.get("/api/rules/status").json()["rules"]}
    assert rules["quarterly_order"]["status"] == "ok"
    horizon = rules["p3_horizon"]  # the BTP matures after the house date
    assert (horizon["status"], horizon["subject"]) == ("breach", "BTP 15/11/2032")


def test_the_instrument_policy_is_served_read_only(client: TestClient) -> None:
    response = client.get("/api/plan/instrument-policy")
    assert response.status_code == 200, response.text
    policy = response.json()
    buckets = {b["bucket"]: b for b in policy["buckets"]}
    assert buckets["P2"]["allowed"][0]["instrument"] == "XEON"
    bonds = buckets["P3"]["allowed"][0]
    assert (bonds["kind"], bonds["countries"], bonds["max_price"]) == ("govt_bond", ["IT", "DE"],
                                                                       "100")  # fmt: skip
    assert buckets["P3"]["fallback"] == "XEON"
    assert buckets["P4"]["under_review"] == ["EIMI"]
    assert "CCT" in policy["never_buy"]


def test_the_trajectory_compares_p3_with_the_plans_line(client: TestClient) -> None:
    transfer(client, "2026-06-02")  # 650 into Broker Orsa, the P3 account
    response = client.get("/api/plan/trajectory")
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["bucket"], body["warning_below"]) == ("P3", "2000.00")
    points = {p["date"]: p for p in body["points"]}
    assert body["points"][0]["date"] == "2026-06-30"  # the first ledger month
    june = points["2026-06-30"]
    assert (june["value"], june["projected"], june["floor"]) == ("650.00", "1000.00", "-1000.00")
    today = points["2026-11-20"]  # today, in place of November's end
    assert today["value"] == "650.00" and today["projected"] is not None
    last = body["points"][-1]
    assert (last["date"], last["value"], last["projected"]) == ("2030-12-31", None, "20500.00")


def test_the_latest_digest_is_served_for_piano(client: TestClient, app: FastAPI) -> None:
    from datetime import UTC, datetime

    from lodestar.adapters.db.digests_repo import DigestRepository

    assert client.get("/api/plan/digest").json() is None
    digests = DigestRepository(app.state.engine)
    digests.add("2027-01", "📊 Riepilogo di gennaio 2027", datetime(2027, 1, 1, 8, tzinfo=UTC))
    digests.add("2027-02", "📊 Riepilogo di febbraio 2027", datetime(2027, 2, 3, 9, tzinfo=UTC))
    digests.mark_sent("2027-02", datetime(2027, 2, 3, 9, 1, tzinfo=UTC))

    body = client.get("/api/plan/digest").json()
    assert body["month"] == "2027-02" and body["text"] == "📊 Riepilogo di febbraio 2027"
    assert body["sent_at"].startswith("2027-02-03T09:01")
