"""The receipt eval runner (issue #140): two images of the synthetic set, scripted fake models."""

import json
import shutil
from datetime import date
from pathlib import Path

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from lodestar.ai.evals.receipts import (
    DEFAULT_CONFIG,
    DEFAULT_DATASET,
    GraphReceiptPredictor,
    label_private,
    load_receipt_cases,
    run_receipts,
)
from lodestar.ai.graphs.parse_message import ParseContext
from lodestar.config.loader import load_config

CASES = {c.id: c for c in load_receipt_cases(DEFAULT_DATASET)}
CTX = ParseContext.from_config(load_config(DEFAULT_CONFIG))


def lines(category: str, amount: str) -> dict[str, object]:
    line = {"date_text": None, "amount": amount, "from_account": "Banca Aurora",
            "to_account": None, "category": category, "subcategory": None, "note": "x",
            "tag": None}  # fmt: skip
    return {"lines": [line]}


def fake(*answers: object) -> GenericFakeChatModel:
    texts = [a if isinstance(a, str) else json.dumps(a) for a in answers]
    return GenericFakeChatModel(messages=iter([AIMessage(content=t) for t in texts]))


def test_the_synthetic_set_has_about_thirty_documents_with_their_files() -> None:
    assert 28 <= len(CASES) <= 40
    assert {"invoice-bike-photo", "bill-electricity-pdf", "bill-phone-scan"} <= set(CASES)
    for case in CASES.values():
        assert (DEFAULT_DATASET.parent / case.image).is_file()


def test_the_runner_scores_each_field_and_the_time_per_receipt(tmp_path: Path) -> None:
    cases = [CASES["rest-card"], CASES["bar-cash"]]
    vision = fake(
        "TRATTORIA DA NELLO SRL\nTOTALE EURO 39,50\nPagamento elettronico 39,50\n02/11/2026 22:10",
        "BAR CENTRALE\nCAFFE 1,30\nCORNETTO 1,50\nTOTALE COMPLESSIVO 2,80\n04/11/2026 08:12",
    )
    parse = fake(
        {"merchant": "Trattoria Da Nello", "date_text": "02/11/2026", "total": "39,50",
         "payment": "card"},
        # wrong: an item's price for the total, and no payment though "Contante" was printed
        {"merchant": "Bar Centrale", "date_text": "04/11/2026", "total": "1,30", "payment": None},
        {"merchant": "Bar Centrale", "date_text": "04/11/2026", "total": "1,30", "payment": None},
        # then the drafts made from the readings: one right category, one wrong
        lines("🍝 Ristoranti", "39.50"),
        lines("🥦 Spesa", "1.30"),
    )  # fmt: skip
    predictor = GraphReceiptPredictor(vision, parse, "glm-ocr+gpt-oss:20b", CTX)
    path, table = run_receipts(
        cases, DEFAULT_DATASET.parent, predictor, tmp_path, date(2026, 12, 5)
    )
    metrics = json.loads(path.read_text("utf-8"))["metrics"]
    assert metrics["total_accuracy"] == 0.5
    assert metrics["date_accuracy"] == 1.0
    assert metrics["merchant_accuracy"] == 1.0
    assert metrics["payment_accuracy"] == 0.5
    assert metrics["all_fields_accuracy"] == 0.5
    assert metrics["category_accuracy"] == 0.5
    assert metrics["seconds_per_receipt"] >= 0
    assert path.name == "2026-12-05_glm-ocr-gpt-oss-20b_3.json"
    assert "total_accuracy" in table


def test_your_photos_get_a_draft_of_their_cases_to_correct(tmp_path: Path) -> None:
    for name in ("a.jpg", "b.png"):
        shutil.copy(DEFAULT_DATASET.parent / "bar-cash.jpg", tmp_path / name)
    shutil.copy(DEFAULT_DATASET.parent / "bill-electricity-pdf.pdf", tmp_path / "c.pdf")
    vision = fake("BAR CENTRALE\nTOTALE 2,80\n04/11/2026", "BAR CENTRALE\nTOTALE 2,80\n04/11/2026")
    answer = {"merchant": "Bar Centrale", "date_text": "04/11/2026", "total": "2,80",
              "payment": "cash"}  # fmt: skip
    bill = {"merchant": "Energia Chiara", "date_text": "10/11/2026", "total": "92,31",
            "due_date_text": "28/11/2026"}  # fmt: skip
    predictor = GraphReceiptPredictor(vision, fake(answer, answer, bill), "glm-ocr+gpt-oss:20b")
    draft = label_private(tmp_path, predictor, sent_on=date(2026, 11, 12))
    rows = [json.loads(line) for line in draft.read_text("utf-8").splitlines()]
    assert [r["image"] for r in rows] == ["a.jpg", "b.png", "c.pdf"]  # a PDF's own text read
    assert (rows[2]["expected"]["total"], rows[2]["expected"]["date"]) == ("92.31", "2026-11-28")
    assert rows[0]["expected"] == {
        "merchant": "Bar Centrale",
        "date": "2026-11-04",
        "total": "2.80",
        "payment": "cash",
        "category": None,  # no parse context given: not measured
    }
