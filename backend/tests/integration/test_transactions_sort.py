"""Sorting Movimenti by a column, over the whole filtered ledger (issue #87)."""

import csv
import io
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

URL = "/api/transactions"


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


def add(client: TestClient, **kw: Any) -> int:
    body = {
        "date": "2026-03-14",
        "amount": "10.00",
        "from_account": "Banca Aurora",
        "category": "🍝 Ristoranti",
        "subcategory": "Pizzeria",
        "note": "pizza",
    } | kw
    response = client.post(URL, json=body)
    assert response.status_code == 201, response.text
    return int(response.json()["id"])


def listed(client: TestClient, field: str = "note", **params: Any) -> list[Any]:
    response = client.get(URL, params={"limit": 500} | params)
    assert response.status_code == 200, response.text
    return [row[field] for row in response.json()["items"]]


def test_the_default_order_is_newest_first(client: TestClient) -> None:
    add(client, date="2026-03-01", note="old")
    add(client, date="2026-03-20", note="new")
    assert listed(client) == ["new", "old"]
    assert listed(client, sort="date", order="desc") == ["new", "old"]
    assert listed(client, sort="date", order="asc") == ["old", "new"]


def test_amount_sorts_by_value_not_by_text(client: TestClient) -> None:
    for amount in ("9.50", "100.00", "25.00"):
        add(client, amount=amount, note=amount)
    assert listed(client, sort="amount", order="asc") == ["9.50", "25.00", "100.00"]
    assert listed(client, sort="amount", order="desc") == ["100.00", "25.00", "9.50"]


def test_categories_sort_by_name_without_the_emoji(client: TestClient) -> None:
    add(client, category="🚲 Trasporti", subcategory=None, note="t")
    add(client, category="🥦 Spesa", subcategory=None, note="s")
    add(client, category="🍝 Ristoranti", subcategory="Pizzeria", note="r-pizzeria")
    add(client, category="🍝 Ristoranti", subcategory="Aperitivo", note="r-aperitivo")
    add(client, category="🎬 Svago", subcategory=None, note="v")
    assert listed(client, sort="category", order="asc") == [
        "r-aperitivo",
        "r-pizzeria",
        "s",
        "v",
        "t",
    ]
    assert listed(client, sort="category", order="desc") == [
        "t",
        "v",
        "s",
        "r-pizzeria",
        "r-aperitivo",
    ]


def test_text_ignores_case_and_accents(client: TestClient) -> None:
    for note in ("caffè", "Birra", "acqua", "Èrba"):
        add(client, note=note)
    assert listed(client, sort="note", order="asc") == ["acqua", "Birra", "caffè", "Èrba"]


def test_accounts_sort_by_the_paying_account_else_the_receiving_one(client: TestClient) -> None:
    add(client, from_account="Contanti", note="cash")
    add(client, from_account=None, to_account="Banca Aurora", note="income")
    add(client, from_account="Libretto Postale", to_account="Broker Orsa", note="transfer")
    assert listed(client, sort="account", order="asc") == ["income", "cash", "transfer"]


def test_empty_values_go_last_both_ways(client: TestClient) -> None:
    add(client, tag="Vacanza B - 2026", note="b")
    add(client, tag=None, note="none")
    add(client, tag="Vacanza A - 2026", note="a")
    assert listed(client, sort="tag", order="asc") == ["a", "b", "none"]
    assert listed(client, sort="tag", order="desc") == ["b", "a", "none"]


def test_pages_hold_every_row_exactly_once_with_ties(client: TestClient) -> None:
    ids = {add(client, note=f"n{i}") for i in range(7)}  # same date, amount, category…
    seen: list[int] = []
    for offset in range(0, 7, 3):
        page = client.get(URL, params={"sort": "amount", "limit": 3, "offset": offset})
        seen += [row["id"] for row in page.json()["items"]]
    assert sorted(seen) == sorted(ids)


def test_sorting_works_with_filters(client: TestClient) -> None:
    add(client, amount="5.00", tag="Vacanza A - 2026", note="a5")
    add(client, amount="50.00", tag="Vacanza A - 2026", note="a50")
    add(client, amount="1.00", note="other")
    params = {"tag": "Vacanza A - 2026", "sort": "amount", "order": "desc"}
    assert listed(client, **params) == ["a50", "a5"]


@pytest.mark.parametrize("params", [{"sort": "id"}, {"sort": "date", "order": "up"}])
def test_unknown_sort_values_are_422(client: TestClient, params: dict[str, str]) -> None:
    assert client.get(URL, params=params).status_code == 422


def exported(client: TestClient, **params: Any) -> list[str]:
    response = client.get(f"{URL}/export", params={"format": "csv"} | params)
    assert response.status_code == 200, response.text
    rows = list(csv.DictReader(io.StringIO(response.text)))
    return [row["note"] for row in rows]


def test_the_export_follows_the_chosen_order_and_is_oldest_first_by_default(
    client: TestClient,
) -> None:
    add(client, date="2026-03-01", amount="50.00", note="old")
    add(client, date="2026-03-20", amount="5.00", note="new")
    assert exported(client) == ["old", "new"]
    assert exported(client, sort="amount", order="asc") == ["new", "old"]
    assert exported(client, sort="date", order="desc") == ["new", "old"]
