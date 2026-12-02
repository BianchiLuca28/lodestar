"""Panoramica: the month summary (#94), spending by category and trip totals (#95)."""

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from lodestar.config.models import AppConfig

URL = "/api/overview/month"
CATEGORIES, TRIPS = "/api/overview/categories", "/api/overview/trips"


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


def add(client: TestClient, **kw: Any) -> None:
    body = {
        "date": "2026-03-09",
        "amount": "60.00",
        "from_account": "Banca Aurora",
        "category": "🍝 Ristoranti",
        "subcategory": "Pizzeria",
    } | kw
    assert client.post("/api/transactions", json=body).status_code == 201


def test_the_month_summary(client: TestClient) -> None:
    add(
        client,
        date="2026-03-27",
        amount="2000.00",
        from_account=None,
        to_account="Banca Aurora",
        category="💰 Stipendio",
        subcategory="Mensilità",
    )
    add(client)  # 60 at a restaurant: discretionary
    add(client, amount="500.00", category="🏡 Affitto", subcategory="Canone")
    body = client.get(URL, params={"month": "2026-03"}).json()
    assert body == {
        "month": "2026-03",
        "income": "2000.00",
        "expenses": "560.00",
        "saved": "1440.00",
        "savings_rate": "0.7200",
        "savings_rate_12m": "0.7200",
        "discretionary": "60.00",
        "cap": "550.00",
    }


def test_categories_left_out_of_stats_are_ignored(client: TestClient) -> None:
    add(client, amount="2000.00", category="📊 Investimenti", subcategory="ETF")  # issue #106
    body = client.get(URL, params={"month": "2026-03"}).json()
    assert body["expenses"] == "0.00"


def test_without_a_cap_rule_the_cap_is_null(app: FastAPI, client: TestClient) -> None:
    config: AppConfig = app.state.config
    app.state.config = config.model_copy(
        update={"rules": [r for r in config.rules if r.kind != "discretionary_cap"]}
    )
    assert client.get(URL, params={"month": "2026-03"}).json()["cap"] is None


def test_the_default_month_is_the_current_one(client: TestClient) -> None:
    body = client.get(URL).json()
    assert len(body["month"]) == 7 and body["income"] == "0.00"


@pytest.mark.parametrize("month", ["2026-13", "march", "2026-3-1"])
def test_an_invalid_month_is_422(client: TestClient, month: str) -> None:
    assert client.get(URL, params={"month": month}).status_code == 422


# Spending by category and trips (issue #95)


def test_spending_by_category_for_the_month(client: TestClient) -> None:
    add(client)  # 60 at a restaurant
    add(client, amount="20.00", from_account=None, to_account="Banca Aurora")  # refunded 20
    add(client, amount="500.00", category="🏡 Affitto", subcategory="Canone")
    add(client, date="2026-04-02", amount="9.00")  # April
    add(client, amount="2000.00", category="📊 Investimenti", subcategory="ETF")  # stats: false
    body = client.get(CATEGORIES, params={"month": "2026-03"}).json()
    assert body == {
        "period": "month",
        "start": "2026-03-01",
        "end": "2026-03-31",
        "categories": [
            {"category": "🏡 Affitto", "spent": "500.00"},
            {"category": "🍝 Ristoranti", "spent": "40.00"},
        ],
    }


def test_spending_by_category_for_the_year_of_the_month(client: TestClient) -> None:
    add(client, date="2026-01-05")
    add(client, date="2026-12-20")
    add(client, date="2025-12-31")  # the year before
    params = {"month": "2026-03", "period": "year"}
    body = client.get(CATEGORIES, params=params).json()
    assert (body["period"], body["start"], body["end"]) == ("year", "2026-01-01", "2026-12-31")
    assert body["categories"] == [{"category": "🍝 Ristoranti", "spent": "120.00"}]


@pytest.mark.parametrize("params", [{"period": "week"}, {"month": "2026-13"}])
def test_invalid_category_params_are_422(client: TestClient, params: dict[str, str]) -> None:
    assert client.get(CATEGORIES, params=params).status_code == 422


def test_trip_totals(client: TestClient) -> None:
    add(client, date="2026-08-03", amount="800.00", tag="Vacanza Zante - 2026")
    add(client, date="2026-08-09", amount="120.00", tag="Vacanza Zante - 2026")
    add(client, date="2025-05-02", amount="300.00", tag="vacanza lisbona")
    add(client, amount="30.00", tag="Compleanno")
    assert client.get(TRIPS).json() == [
        {
            "tag": "Vacanza Zante - 2026",
            "spent": "920.00",
            "first_day": "2026-08-03",
            "last_day": "2026-08-09",
        },
        {
            "tag": "vacanza lisbona",
            "spent": "300.00",
            "first_day": "2025-05-02",
            "last_day": "2025-05-02",
        },
    ]


# Cash net worth (issue #96)

NET_WORTH = "/api/overview/net-worth"


def test_net_worth_by_month_up_to_the_chosen_month(client: TestClient) -> None:
    salary = {"from_account": None, "to_account": "Banca Aurora", "category": "💰 Stipendio"}
    add(client, date="2026-01-27", amount="2000.00", **salary, subcategory="Mensilità")
    add(client)  # 60 at a restaurant in March
    add(
        client,
        date="2026-02-03",
        amount="500.00",
        to_account="Broker Orsa",
        category="📊 Investimenti",
        subcategory="ETF",
    )  # a transfer
    add(client, date="2026-04-02", amount="9.00")  # after the chosen month
    assert client.get(NET_WORTH, params={"month": "2026-03"}).json() == [
        {"month": "2026-01", "cash": "2000.00", "positions": []},
        {"month": "2026-02", "cash": "2000.00", "positions": []},
        {"month": "2026-03", "cash": "1940.00", "positions": []},
    ]


def test_net_worth_adds_the_positions_held_at_each_month_end(client: TestClient) -> None:
    salary = {"from_account": None, "to_account": "Broker Orsa", "category": "💰 Stipendio"}
    add(client, date="2026-01-27", amount="2000.00", **salary, subcategory="Mensilità")
    etf = client.post(
        "/api/instruments",
        json={"isin": "IE00BK5BQT80", "name": "VWCE", "asset_class": "equity_etf", "bucket": "P4"},
    ).json()["id"]
    bond = client.post(
        "/api/instruments",
        json={
            "isin": "IT0005494239",
            "name": "BTP 15/11/2032",
            "asset_class": "govt_bond",
            "bucket": "P3",
            "maturity": "2032-11-15",
        },
    ).json()["id"]
    for body in (
        {"date": "2026-02-10", "instrument_id": etf, "side": "buy", "quantity": "10",
         "price": "100", "account": "Broker Orsa"},
        {"date": "2026-03-04", "instrument_id": bond, "side": "buy", "quantity": "500",
         "price": "98", "account": "Broker Orsa"},
    ):  # fmt: skip
        assert client.post("/api/trades", json=body).status_code == 201
    for day, price in (("2026-02-27", "105"), ("2026-03-31", "120")):
        prices = f"/api/instruments/{etf}/prices"
        assert client.post(prices, json={"date": day, "price": price}).status_code == 201

    assert client.get(NET_WORTH, params={"month": "2026-03"}).json() == [
        {"month": "2026-01", "cash": "2000.00", "positions": []},
        # the ETF's cash left the broker; it is worth 10 × 105 at February's end
        {
            "month": "2026-02",
            "cash": "1000.00",
            "positions": [{"bucket": "P4", "value": "1050.00", "at_cost": False}],
        },
        # the bond has no price yet: valued at what it cost, and flagged
        {
            "month": "2026-03",
            "cash": "510.00",
            "positions": [
                {"bucket": "P3", "value": "490.00", "at_cost": True},
                {"bucket": "P4", "value": "1200.00", "at_cost": False},
            ],
        },
    ]


def test_net_worth_of_an_empty_ledger_is_empty(client: TestClient) -> None:
    assert client.get(NET_WORTH).json() == []


def test_net_worth_with_an_invalid_month_is_422(client: TestClient) -> None:
    assert client.get(NET_WORTH, params={"month": "2026-13"}).status_code == 422


BALANCES = "/api/overview/balances"


def test_balances_at_the_month_end_with_the_total(client: TestClient) -> None:
    add(
        client,
        date="2026-02-27",
        amount="1000.00",
        from_account=None,
        to_account="Banca Aurora",
        category="💰 Stipendio",
        subcategory="Mensilità",
    )
    add(
        client,
        date="2026-02-28",
        amount="100.00",
        to_account="Contanti",
        category="❓ Varie",
        subcategory=None,
    )  # a transfer
    add(client, date="2026-03-01", amount="60.00")  # after February
    body = client.get(BALANCES, params={"month": "2026-02"}).json()
    assert body["date"] == "2026-02-28"
    assert body["total"] == "1000.00"
    balances = {a["account"]: a["balance"] for a in body["accounts"]}
    assert balances["Banca Aurora"] == "900.00" and balances["Contanti"] == "100.00"
    assert balances["Libretto Postale"] == "0.00"  # every account, even empty ones
    assert list(balances) == [
        "Banca Aurora",
        "Contanti",
        "Carta Nebbia",
        "Broker Orsa",
        "Libretto Postale",
    ]  # in config order


SAVINGS = "/api/overview/savings-rate"


def test_the_savings_rate_of_each_month_against_the_target(client: TestClient) -> None:
    salary = {"from_account": None, "to_account": "Banca Aurora", "category": "💰 Stipendio"}
    add(client, date="2026-01-27", amount="2000.00", **salary, subcategory="Mensilità")
    add(client, date="2026-01-09", amount="400.00")  # 80% saved
    add(client, date="2026-03-27", amount="2000.00", **salary, subcategory="Mensilità")
    add(client)  # 60 at a restaurant in March
    add(client, date="2026-03-12", amount="1600.00")  # 17% saved: below the 30% target
    assert client.get(SAVINGS, params={"month": "2026-03"}).json() == {
        "target": "0.3000",
        "months": [
            {"month": "2026-01", "rate": "0.8000", "below": False},
            {"month": "2026-02", "rate": None, "below": False},  # no income
            {"month": "2026-03", "rate": "0.1700", "below": True},
        ],
    }


def test_without_a_savings_rate_rule_there_is_no_target(app: FastAPI, client: TestClient) -> None:
    config: AppConfig = app.state.config
    app.state.config = config.model_copy(
        update={"rules": [r for r in config.rules if r.kind != "savings_rate"]}
    )
    salary = {"from_account": None, "to_account": "Banca Aurora", "category": "💰 Stipendio"}
    add(client, date="2026-03-27", amount="2000.00", **salary, subcategory="Mensilità")
    body = client.get(SAVINGS, params={"month": "2026-03"}).json()
    assert body == {
        "target": None,
        "months": [{"month": "2026-03", "rate": "1.0000", "below": False}],
    }


def test_the_savings_rate_of_an_empty_ledger(client: TestClient) -> None:
    assert client.get(SAVINGS).json() == {"target": "0.3000", "months": []}
