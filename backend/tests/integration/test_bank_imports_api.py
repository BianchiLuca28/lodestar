"""Upload a bank statement: every movement becomes a draft to review (issue #134)."""

from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).parents[3]
INTESA = ROOT / "config.example" / "bank" / "intesa_lista_operazioni.xlsx"
FINECO = ROOT / "config.example" / "bank" / "fineco_movimenti.xlsx"
URL = "/api/bank-imports"


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


def upload(
    client: TestClient, content: bytes, account: str = "Banca Aurora", name: str = "lista.xlsx"
) -> Any:
    return client.post(URL, params={"account": account, "file_name": name}, content=content)


def test_an_intesa_statement_becomes_one_draft_per_movement(client: TestClient) -> None:
    response = upload(client, INTESA.read_bytes(), name="lista_operazioni.xlsx")
    assert response.status_code == 201, response.text
    report = response.json()
    assert (report["format"], report["account"], report["file_name"]) == (
        "Intesa Sanpaolo",
        "Banca Aurora",
        "lista_operazioni.xlsx",
    )
    assert (report["rows_read"], report["drafts_created"]) == (15, 14)
    assert report["skipped"] == [{"row": 20, "reason": "notBooked"}]  # the 20/11 Coop, pending

    drafts = client.get("/api/drafts", params={"status": "pending"}).json()
    assert len(drafts) == 14 and {d["source"] for d in drafts} == {"bank_xlsx"}
    assert {d["bank_import_id"] for d in drafts} == {report["id"]}
    salary = next(d for d in drafts if d["lines"][0]["note"] == "Stipendio O Pensione")
    [line] = salary["lines"]
    assert (line["date"], line["amount"], line["from_account"], line["to_account"]) == (
        "2026-10-27",
        "2150.00",
        None,
        "Banca Aurora",
    )
    assert line["category"] == ""  # to choose; suggestions come later (#137)
    assert "MITT. NEBULA SRL" in salary["origin_text"]  # the bank's details, as the origin
    rent = next(d for d in drafts if "Affitto" in (d["origin_text"] or ""))
    assert (rent["lines"][0]["amount"], rent["lines"][0]["from_account"]) == (
        "600.00",
        "Banca Aurora",
    )


def test_nothing_reaches_the_ledger_until_a_draft_is_approved(client: TestClient) -> None:
    upload(client, INTESA.read_bytes())
    assert client.get("/api/transactions").json()["total"] == 0
    drafts = client.get("/api/drafts", params={"status": "pending"}).json()
    coop = next(d for d in drafts if d["lines"][0]["amount"] == "61.27")
    refused = client.post(f"/api/drafts/{coop['id']}/approve")
    assert refused.status_code == 422  # no category yet
    [line] = coop["lines"]
    edited = {**line, "category": "🥦 Spesa", "subcategory": "Supermercato"}
    edited.pop("possible_duplicates", None)
    assert (
        client.put(f"/api/drafts/{coop['id']}/lines", json={"lines": [edited]}).status_code == 200
    )
    assert client.post(f"/api/drafts/{coop['id']}/approve").status_code == 200
    [row] = client.get("/api/transactions").json()["items"]
    assert (row["amount"], row["category"], row["source"]) == ("61.27", "🥦 Spesa", "bank_xlsx")


@pytest.mark.parametrize(
    ("content", "account", "key", "field"),
    [
        (b"Data;Importo\n03/11/2026;-12,50\n", "Banca Aurora", "error.notXlsx", "file"),
        (FINECO.read_bytes(), "Banca Aurora", "error.unknownBankFormat", "file"),
        (INTESA.read_bytes(), "Banca Fantasma", "error.unknownAccount", "account"),
    ],
)
def test_a_wrong_upload_is_refused_and_creates_nothing(
    client: TestClient, content: bytes, account: str, key: str, field: str
) -> None:
    response = upload(client, content, account=account)
    body = response.json()
    assert (response.status_code, body["key"], body["field"]) == (422, key, field)
    assert client.get("/api/drafts").json() == []


def test_bank_drafts_are_not_sent_to_telegram(app: FastAPI, client: TestClient) -> None:
    from lodestar.adapters.db.drafts_repo import DraftRepository

    upload(client, INTESA.read_bytes())
    assert DraftRepository(app.state.engine).unsent_telegram() == []
