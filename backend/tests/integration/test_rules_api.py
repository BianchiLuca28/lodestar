"""Piano's rule status from the ledger, the positions and rules.yaml (issue #164)."""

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


def line(client: TestClient, **kw: Any) -> None:
    body = {
        "date": "2026-10-05",
        "amount": "1000.00",
        "from_account": "Banca Aurora",
        "category": "🏡 Affitto",
        "subcategory": "Canone",
    } | kw
    response = client.post("/api/transactions", json=body)
    assert response.status_code == 201, response.text


def by_kind(client: TestClient) -> dict[str, dict[str, Any]]:
    response = client.get("/api/rules/status")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["date"] == TODAY.isoformat()
    return {r["kind"]: r for r in body["rules"]}


def test_every_rule_of_rules_yaml_is_listed_in_order(client: TestClient) -> None:
    kinds = [r["kind"] for r in client.get("/api/rules/status").json()["rules"]]
    assert kinds == [
        "discretionary_cap", "p1_range", "safety_valve", "surplus", "contributions",
        "quarterly_order", "maturity_reinvestment", "p3_horizon", "trajectory",
        "emergency_fund", "never_touch", "p4_review_threshold", "savings_rate",
    ]  # fmt: skip
    rules = by_kind(client)
    order = rules["quarterly_order"]  # October, an order month, ended without a P3 order
    assert (order["status"], order["notes"], order["dates"]) == ("breach", ["orderMissed"],
                                                                 {"due": "2026-10-31"})  # fmt: skip
    assert rules["maturity_reinvestment"]["notes"] == ["noMaturity"]
    horizon = rules["p3_horizon"]
    assert (horizon["status"], horizon["notes"]) == ("ok", ["bondsUntilSwitch"])
    assert horizon["dates"] == {"house": "2031-06-30", "switch": "2030-06-30"}
    assert rules["discretionary_cap"]["plan_section"] == ["5.6"]


def test_the_rules_read_the_ledger(client: TestClient) -> None:
    line(client, from_account=None, to_account="Banca Aurora", amount="2000.00",
         category="💰 Stipendio", subcategory="Mensilità", date="2026-10-01")  # fmt: skip
    line(client)  # rent in October: 50% saved
    line(client, date="2026-11-10", amount="520.00", category="🍝 Ristoranti",
         subcategory="Trattoria")  # this month, over 90% of the 550 cap  # fmt: skip
    line(client, date="2026-11-12", amount="40.00", from_account="Libretto Postale",
         category="🏦 Banca", subcategory="Commissioni")  # out of P2  # fmt: skip

    rules = by_kind(client)
    cap = rules["discretionary_cap"]
    assert (cap["status"], cap["figures"]) == ("warning", {"spent": "520.00", "limit": "550.00"})
    p1 = rules["p1_range"]  # 2000 − 1000 − 520 = 480, under the 1200 minimum
    assert (p1["status"], p1["subject"], p1["figures"]["balance"]) == ("breach", "Banca Aurora",
                                                                     "480.00")  # fmt: skip
    rate = rules["savings_rate"]
    assert (rate["status"], rate["period"], rate["figures"]["rate"]) == ("ok", "2026-10", "0.5000")
    assert rules["never_touch"]["status"] == "warning"
    assert rules["never_touch"]["figures"] == {"P2": "40.00", "P4": "0.00"}
    assert rules["emergency_fund"]["status"] == "breach"  # P2 below 6 months of spending
    assert rules["p4_review_threshold"]["figures"] == {"above": "8000.00"}  # never P4's value
    assert rules["trajectory"]["status"] == "warning"  # P3 empty, far under the projection


def test_the_monthly_calendar_reads_the_ledger(client: TestClient) -> None:
    line(client, from_account=None, to_account="Banca Aurora", amount="2000.00",
         category="💰 Stipendio", subcategory="Mensilità", date="2026-10-01")  # fmt: skip
    line(client, date="2026-11-02", amount="650.00", to_account="Broker Orsa",
         category="📊 Investimenti", subcategory="ETF")  # the transfer, on time  # fmt: skip
    line(client, date="2026-11-10", amount="200.00", category="🥦 Spesa",
         subcategory=None)  # 2000 − 650 − 200 = 1150, under the 1200 floor  # fmt: skip

    rules = by_kind(client)
    pay = rules["contributions"]  # no VWCE purchase this month, past its day 6
    assert (pay["status"], pay["notes"]) == ("breach", ["transferOnTime", "planMissing"])
    assert pay["figures"]["paid"] == "650.00"
    valve = rules["safety_valve"]
    assert (valve["status"], valve["notes"]) == ("warning", ["valveNextMonth"])
    assert valve["figures"]["lowest"] == "1150.00"
    assert valve["figures"]["reduced:P3"] == "175.00"
    surplus = rules["surplus"]  # the quarter ends on 31/12
    assert (surplus["status"], surplus["notes"], surplus["period"]) == ("ok", ["quarterOpen"],
                                                                        "2026-12")  # fmt: skip
    assert surplus["subject"] == "P3"
