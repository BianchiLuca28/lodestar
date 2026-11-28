"""The ledger records when a line was last edited by hand (issue #90). Not shown anywhere."""

import csv
import io
import sqlite3
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from lodestar.adapters.db.drafts_repo import DraftRepository
from lodestar.config.catalog import catalog_of
from lodestar.domain.ledger import LineInput

URL = "/api/transactions"


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


def add(client: TestClient) -> int:
    body = {
        "date": "2026-03-14",
        "amount": "12.50",
        "from_account": "Banca Aurora",
        "category": "🍝 Ristoranti",
        "subcategory": "Pizzeria",
        "note": "pizza",
    }
    response = client.post(URL, json=body)
    assert response.status_code == 201, response.text
    return int(response.json()["id"])


def updated_at(app: FastAPI, transaction_id: int) -> Any:
    with sqlite3.connect(app.state.db_path) as conn:
        row = conn.execute(
            "SELECT updated_at FROM transactions WHERE id = ?", (transaction_id,)
        ).fetchone()
    return row[0]


def test_a_new_line_has_never_been_edited(app: FastAPI, client: TestClient) -> None:
    manual = add(client)
    drafts = DraftRepository(app.state.engine)
    line = LineInput(
        date=date(2026, 3, 14),
        amount=Decimal("3.00"),
        from_account="Banca Aurora",
        to_account=None,
        category="🍝 Ristoranti",
        subcategory="Caffè",
        note="caffè",
        tag=None,
        exclude_from_stats=False,
    )
    draft_id = drafts.create([line], "telegram", "caffè 3").draft.id
    assert draft_id is not None
    drafts.approve(draft_id, catalog_of(app.state.config))
    with sqlite3.connect(app.state.db_path) as conn:
        values = [r[0] for r in conn.execute("SELECT updated_at FROM transactions")]
    assert len(values) == 2 and values == [None, None]
    assert updated_at(app, manual) is None


def test_an_edit_sets_it_and_a_later_edit_moves_it_forward(
    app: FastAPI, client: TestClient
) -> None:
    line_id = add(client)
    assert client.patch(f"{URL}/{line_id}", json={"note": "pizza da Zi Nenè"}).status_code == 200
    first = updated_at(app, line_id)
    assert first is not None

    assert client.patch(f"{URL}/{line_id}", json={"amount": "13.00"}).status_code == 200
    second = updated_at(app, line_id)
    assert second > first


def test_a_rejected_edit_leaves_it_unchanged(app: FastAPI, client: TestClient) -> None:
    line_id = add(client)
    client.patch(f"{URL}/{line_id}", json={"note": "first edit"})
    before = updated_at(app, line_id)

    response = client.patch(f"{URL}/{line_id}", json={"category": "Pizza"})
    assert response.status_code == 422
    assert updated_at(app, line_id) == before


def test_it_is_not_in_the_api_nor_in_the_export(client: TestClient) -> None:
    line_id = add(client)
    client.patch(f"{URL}/{line_id}", json={"note": "edited"})
    assert "updated_at" not in client.get(URL).json()["items"][0]
    exported = client.get(f"{URL}/export", params={"format": "csv"}).text
    assert "updated_at" not in next(csv.reader(io.StringIO(exported)))
