"""Panoramica's month summary (issue #94)."""

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from lodestar.config.models import AppConfig

URL = "/api/overview/month"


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
