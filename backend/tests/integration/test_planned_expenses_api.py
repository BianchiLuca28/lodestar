"""Planned expenses through the API and the CSV import (issue #167, design §5, F16)."""

import datetime as dt
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from lodestar.api.instruments import get_today
from lodestar.jobs.planned_import import PlannedNotEmpty, run_import

TODAY = dt.date(2026, 12, 8)
ROOT = Path(__file__).parents[3]
EXAMPLE = ROOT / "config.example"


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    app.dependency_overrides[get_today] = lambda: TODAY
    return TestClient(app)


def create(client: TestClient, **change: Any) -> dict[str, Any]:
    body = {"name": "Auto", "amount": "10000.00", "expected_date": "2027-01-15",
            "note": None} | change  # fmt: skip
    response = client.post("/api/planned-expenses", json=body)
    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    return created


def listed(client: TestClient) -> list[dict[str, Any]]:
    response = client.get("/api/planned-expenses")
    assert response.status_code == 200, response.text
    items: list[dict[str, Any]] = response.json()
    return items


def test_created_expenses_are_listed_with_their_highlight_in_plan_order(
    client: TestClient,
) -> None:
    car = create(client)
    assert car == {"id": car["id"], "name": "Auto", "amount": "10000.00",
                   "expected_date": "2027-01-15", "status": "planned", "note": None,
                   "due_soon": True}  # fmt: skip
    create(client, name="Telefono", amount="300", expected_date=None, note=" quando si rompe ")
    create(client, name="Divano", amount="899.90", expected_date="2027-06-01")

    items = listed(client)
    assert [i["name"] for i in items] == ["Auto", "Divano", "Telefono"]
    assert [i["due_soon"] for i in items] == [True, False, False]
    assert items[2]["amount"] == "300.00"
    assert items[2]["note"] == "quando si rompe"


@pytest.mark.parametrize(
    ("change", "key", "field"),
    [({"amount": "0"}, "error.invalidAmount", "amount"),
     ({"amount": "12.345"}, "error.invalidAmount", "amount"),
     ({"amount": "-3"}, "error.invalidAmount", "amount"),
     ({"name": " "}, "error.required", "name")],
)  # fmt: skip
def test_invalid_expenses_are_refused_with_the_field(
    client: TestClient, change: dict[str, Any], key: str, field: str
) -> None:
    body = {"name": "Auto", "amount": "10", "expected_date": None, "note": None} | change
    response = client.post("/api/planned-expenses", json=body)
    assert response.status_code == 422
    assert (response.json()["key"], response.json()["field"]) == (key, field)


def test_an_expense_is_edited_and_its_date_cleared(client: TestClient) -> None:
    car = create(client)
    body = {"name": "Auto usata", "amount": "7500.50", "expected_date": None, "note": "km 0"}
    response = client.put(f"/api/planned-expenses/{car['id']}", json=body)
    assert response.status_code == 200, response.text
    assert response.json() | {"id": 0} == body | {"id": 0, "status": "planned",
                                                  "due_soon": False}  # fmt: skip
    missing = client.put("/api/planned-expenses/999", json=body)
    assert missing.status_code == 404


def test_the_status_moves_between_planned_done_and_cancelled(client: TestClient) -> None:
    car = create(client)
    path = f"/api/planned-expenses/{car['id']}/status"
    done = client.patch(path, json={"status": "done"})
    assert (done.status_code, done.json()["status"], done.json()["due_soon"]) == (200, "done",
                                                                                 False)  # fmt: skip
    assert client.patch(path, json={"status": "cancelled"}).json()["status"] == "cancelled"
    assert client.patch(path, json={"status": "planned"}).json()["due_soon"] is True
    assert client.patch(path, json={"status": "lost"}).status_code == 422


def test_the_fake_persona_loads_its_planned_expenses_once(tmp_path: Path) -> None:
    written = run_import(EXAMPLE / "planned_expenses.csv", tmp_path)
    assert written == 2
    with pytest.raises(PlannedNotEmpty):
        run_import(EXAMPLE / "planned_expenses.csv", tmp_path)
