"""Invoices and bills (issue #157, ADR 0029): a PDF sent on Telegram or uploaded becomes a draft
like a receipt photo, dated on the bill's due date; once approved, the bank's direct debit for it
is recognised as already recorded. Scripted fake models: the parse model's answers in order (the
document's fields, then the lines); a digital PDF never reaches the OCR model."""

import importlib.util
import json
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from lodestar.adapters.db.drafts_repo import DraftRepository
from lodestar.adapters.db.inbound_repo import InboundRepository
from lodestar.adapters.embeddings import HashingEmbedder
from lodestar.adapters.receipt_store import ReceiptStore
from lodestar.adapters.telegram import parse_update
from lodestar.ai.graphs.parse_message import ParseContext
from lodestar.config.loader import load_config
from lodestar.config.models import AppConfig
from lodestar.config.settings import Settings
from lodestar.jobs.parse_inbound import Receipts, parse_pending
from lodestar.main import create_app

ROOT = Path(__file__).parents[3]
INTESA = ROOT / "config.example" / "bank" / "intesa_lista_operazioni.xlsx"
SENT = datetime(2026, 10, 20, 9, 0, tzinfo=UTC)  # the bill arrives before its due date


def _samples() -> ModuleType:
    spec = importlib.util.spec_from_file_location("gen_receipts", ROOT / "backend" / "scripts" /
                                                  "gen_receipts.py")  # fmt: skip
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# The direct debit in the Intesa sample: 02/11/2026, 54,80, "Luce e Gas Felsina".
BILL = _samples().text_pdf(((
    ("LUCE E GAS FELSINA S.p.A.", "", 34), ("P.IVA 99887766554", "", 20),
    ("Intestatario:", "", 22), ("Giulia Verdi", "", 26),
    ("Bolletta n. 2026/0000123 del 15/10/2026", "", 24),
    ("Totale imponibile", "49,82", 22), ("IVA 10%", "4,98", 22),
    ("TOTALE DA PAGARE", "54,80", 30), ("Scadenza: 02/11/2026", "", 26),
    ("Pagamento: addebito diretto SEPA", "", 22),
),))  # fmt: skip
FIELDS = {
    "merchant": "Luce e Gas Felsina",
    "date_text": "15/10/2026",
    "due_date_text": "02/11/2026",
    "total": "54,80",
    "payment": None,
    "purpose": "energia elettrica e gas",
}
LINE = {
    "date_text": "02/11/2026",
    "amount": "54.80",
    "from_account": "Banca Aurora",
    "to_account": None,
    "category": "💡 Bollette",
    "subcategory": "Luce",
    "note": "Luce e Gas Felsina",
    "tag": None,
}
LINES = json.dumps({"lines": [LINE]})


def fake(*answers: object) -> GenericFakeChatModel:
    texts = [a if isinstance(a, str) else json.dumps(a) for a in answers]
    return GenericFakeChatModel(messages=iter([AIMessage(content=t) for t in texts]))


def from_telegram(app: FastAPI) -> TestClient:
    """The bill sent to the bot as a PDF file, kept by the poller, then read."""
    store: ReceiptStore = app.state.photos
    raw = {"update_id": 9, "message": {
        "message_id": 9, "from": {"id": 42}, "chat": {"id": 42}, "date": int(SENT.timestamp()),
        "document": {"file_id": "f", "mime_type": "application/pdf", "file_name": "bolletta.pdf"},
    }}  # fmt: skip
    parsed = parse_update(raw)
    assert parsed is not None
    inbound = InboundRepository(app.state.engine)
    inbound.add(parsed, raw, parsed.sent_at, store.save("9", BILL))
    said: list[str] = []
    parse_pending(
        fake(FIELDS, LINES),
        ParseContext.from_config(load_config(ROOT / "config.example")),
        inbound,
        DraftRepository(app.state.engine),
        trip_tag_at=lambda _: None,
        receipts=Receipts(fake(), store, lambda _, text: said.append(text)),
    )
    assert said == []
    return TestClient(app)


def test_a_pdf_bill_from_telegram_is_drafted_on_its_due_date_still_ahead(app: FastAPI) -> None:
    client = from_telegram(app)
    [draft] = client.get("/api/drafts").json()
    assert draft["source"] == "receipt"
    assert draft["review_note"] is None
    assert [(line["date"], line["amount"]) for line in draft["lines"]] == [("2026-11-02", "54.80")]
    assert "TOTALE DA PAGARE 54,80" in draft["photo_text"]  # the PDF's own text

    shown = client.get(f"/api/drafts/{draft['id']}/photo")  # its first page, as a picture
    assert (shown.status_code, shown.headers["content-type"]) == (200, "image/jpeg")
    assert shown.content.startswith(bytes([0xFF, 0xD8]))


def test_the_bank_s_direct_debit_for_an_approved_bill_is_already_recorded(app: FastAPI) -> None:
    client = from_telegram(app)
    [draft] = client.get("/api/drafts").json()
    assert client.post(f"/api/drafts/{draft['id']}/approve").status_code == 200
    where = {"account": "Banca Aurora", "file_name": "lista.xlsx"}
    report = client.post("/api/bank-imports", content=INTESA.read_bytes(), params=where).json()
    assert [s["reason"] for s in report["skipped"] if s["reason"] != "notBooked"] == ["inLedger"]
    pending = [d for d in client.get("/api/drafts").json() if d["status"] == "pending"]
    drafted = [line["amount"] for d in pending for line in d["lines"]]
    assert drafted and "54.80" not in drafted  # the debit is not drafted again


@pytest.fixture
def api(example_config: AppConfig, settings: Settings) -> tuple[TestClient, Settings]:
    app = create_app(example_config, settings, HashingEmbedder(), {},
                     chat=fake(FIELDS, LINES), vision=fake())  # fmt: skip
    return TestClient(app), settings


def test_a_pdf_uploaded_in_the_inbox_becomes_a_draft_and_is_kept(
    api: tuple[TestClient, Settings],
) -> None:
    client, settings = api
    response = client.post("/api/receipts", params={"file_name": "bolletta.pdf"}, content=BILL,
                           headers={"content-type": "application/octet-stream"})  # fmt: skip
    assert response.status_code == 201, response.text
    assert response.json()["lines"][0]["amount"] == "54.80"
    kept = [p.suffix for p in (settings.data_dir / "receipts").iterdir()]
    assert kept == [".pdf"]  # the original, for the Inbox and the backups
