"""A bank Lodestar doesn't know: the user maps its columns once, with the local model's guess,
and from then on its statements import like Intesa's and Fineco's (issue #144)."""

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from lodestar.adapters.embeddings import HashingEmbedder
from lodestar.config.models import AppConfig
from lodestar.config.settings import Settings
from lodestar.main import create_app

ROOT = Path(__file__).parents[3]
OTHER = (ROOT / "config.example" / "bank" / "altra_banca_statement.xlsx").read_bytes()
INTESA = (ROOT / "config.example" / "bank" / "intesa_lista_operazioni.xlsx").read_bytes()
HEADER = ["Type", "Started Date", "Description", "Amount", "Fee", "Currency", "State", "Balance"]
COLUMNS = {"date": "Started Date", "note": "Description", "amount": "Amount",
           "details": "Type", "status": "State", "skip": ["PENDING", "REVERTED"],
           "date_format": "ymd", "decimal": "."}  # fmt: skip


def fake(*answers: Any) -> GenericFakeChatModel:
    texts = [a if isinstance(a, str) else json.dumps(a) for a in answers]
    return GenericFakeChatModel(messages=iter([AIMessage(content=t) for t in texts]))


class Down(GenericFakeChatModel):
    def invoke(self, *args: Any, **kwargs: Any) -> Any:
        raise ConnectionError("ollama is off")


def client(config: AppConfig, settings: Settings, chat: Any = None) -> TestClient:
    return TestClient(create_app(config, settings, HashingEmbedder(), {}, chat=chat or fake()))


def detect(api: TestClient, content: bytes = OTHER) -> Any:
    return api.post("/api/bank-formats/detect", content=content)


def preview(api: TestClient, columns: dict[str, Any], content: bytes = OTHER) -> Any:
    return api.post("/api/bank-formats/preview", params={"columns": json.dumps(columns)},
                    content=content)  # fmt: skip


def upload(api: TestClient, content: bytes = OTHER, **params: str) -> Any:
    query = {"account": "Banca Aurora", "file_name": "statement.xlsx"} | params
    return api.post("/api/bank-imports", params=query, content=content)


def save(api: TestClient, label: str = "Revolut", columns: dict[str, Any] = COLUMNS) -> Any:
    return api.post("/api/bank-formats",
                    json={"label": label, "header": HEADER, "columns": columns})  # fmt: skip


def test_an_unknown_file_shows_its_table_and_the_model_s_guess(
    example_config: AppConfig, settings: Settings
) -> None:
    api = client(example_config, settings, fake(COLUMNS | {"money_in": None}))
    assert upload(api).json()["key"] == "error.unknownBankFormat"
    found = detect(api).json()
    assert (found["sheet"], found["header_row"], found["data_rows"]) == ("Statement", 4, 6)
    assert [c["name"] for c in found["columns"]] == HEADER
    assert found["rows"][1][:4] == ["CARD_PAYMENT", "2026-11-18 14:02:11", "Libreria Rossi",
                                    "-12.50"]  # fmt: skip
    assert found["values"]["State"] == ["COMPLETED", "PENDING", "REVERTED"]
    assert found["guess"]["amount"] == "Amount" and found["guess"]["skip"] == [
        "PENDING",
        "REVERTED",
    ]
    assert (found["known"], found["model_down"]) == (None, False)


def test_with_the_model_down_or_wrong_the_form_starts_empty(
    example_config: AppConfig, settings: Settings
) -> None:
    down = detect(client(example_config, settings, Down(messages=iter([])))).json()
    assert (down["guess"], down["model_down"]) == (None, True)
    wrong = COLUMNS | {"amount": "Balance", "money_in": "Amount"}
    invalid = detect(client(example_config, settings, fake(wrong, wrong))).json()
    assert (invalid["guess"], invalid["model_down"]) == (None, False)


def test_a_known_file_is_said_to_be_known(example_config: AppConfig, settings: Settings) -> None:
    assert detect(client(example_config, settings, fake("{}", "{}")), INTESA).json()["known"] == (
        "Intesa Sanpaolo"
    )


def test_the_preview_shows_the_first_movements_as_they_would_be_drafted(
    example_config: AppConfig, settings: Settings
) -> None:
    api = client(example_config, settings)
    shown = preview(api, COLUMNS)
    assert shown.status_code == 200, shown.text
    body = shown.json()
    assert body["movements"] == 4
    assert body["lines"][0] == {"row": 6, "date": "2026-11-18", "amount": "12.50",
                                "direction": "out", "note": "Libreria Rossi"}  # fmt: skip
    assert body["lines"][1]["amount"] == "1250.00" and body["lines"][1]["direction"] == "in"
    assert [(s["row"], s["reason"]) for s in body["skipped"]] == [
        (5, "notBooked"),
        (10, "notBooked"),
    ]
    assert api.get("/api/drafts").json() == []  # nothing drafted, nothing saved
    assert [f["name"] for f in api.get("/api/bank-formats").json()] == ["intesa", "fineco"]


def test_a_wrong_mapping_is_refused_with_a_message(
    example_config: AppConfig, settings: Settings
) -> None:
    api = client(example_config, settings)
    text_amount = preview(api, COLUMNS | {"amount": "Description"})
    assert (text_amount.status_code, text_amount.json()["key"]) == (422, "error.mapBadAmounts")
    italian_dates = preview(api, COLUMNS | {"date_format": "dmy"})
    assert italian_dates.json()["key"] == "error.mapBadDates"
    missing = preview(api, COLUMNS | {"amount": "Importo"})
    assert missing.json()["key"] == "error.badColumns"


def test_a_saved_format_is_recognised_on_the_next_upload(
    example_config: AppConfig, settings: Settings
) -> None:
    api = client(example_config, settings)
    saved = save(api)
    assert saved.status_code == 201, saved.text
    assert saved.json()["name"].startswith("saved-") and saved.json()["label"] == "Revolut"

    report = upload(api)
    assert report.status_code == 201, report.text
    body = report.json()
    assert (body["format"], body["rows_read"], body["drafts_created"]) == ("Revolut", 6, 4)
    drafts = api.get("/api/drafts", params={"status": "pending"}).json()
    assert {d["source"] for d in drafts} == {"bank_xlsx"}
    top_up = next(d for d in drafts if d["lines"][0]["note"] == "Top-up by *0001")
    assert (top_up["lines"][0]["amount"], top_up["lines"][0]["to_account"]) == (
        "1250.00",
        "Banca Aurora",
    )
    assert top_up["origin_text"] == "TOPUP"  # the details column
    listed = api.get("/api/bank-imports").json()
    assert listed[0]["format"] == "Revolut"


def test_a_format_can_be_chosen_at_upload(example_config: AppConfig, settings: Settings) -> None:
    api = client(example_config, settings)
    name = save(api).json()["name"]
    assert upload(api, format=name).json()["format"] == "Revolut"
    refused = upload(api, INTESA, format=name)
    assert refused.json()["key"] == "error.formatDoesNotFit"
    assert upload(api, format="nope").json()["key"] == "error.unknownBankFormat"
    assert upload(api, INTESA, format="intesa").status_code == 201


def test_a_saved_format_is_renamed_and_deleted(
    example_config: AppConfig, settings: Settings
) -> None:
    api = client(example_config, settings)
    saved = save(api).json()
    renamed = api.patch(f"/api/bank-formats/{saved['id']}", json={"label": "Revolut EUR"})
    assert renamed.json()["label"] == "Revolut EUR"
    assert upload(api).json()["format"] == "Revolut EUR"
    assert api.patch(f"/api/bank-formats/{saved['id']}",
                     json={"label": "fineco"}).status_code == 409  # fmt: skip

    assert api.delete(f"/api/bank-formats/{saved['id']}").status_code == 204
    assert upload(api).json()["key"] == "error.unknownBankFormat"
    assert api.get("/api/bank-imports").json()[0]["format"] == saved["name"]  # kept
    assert api.delete(f"/api/bank-formats/{saved['id']}").status_code == 404


def test_a_name_or_a_header_already_taken_is_refused(
    example_config: AppConfig, settings: Settings
) -> None:
    api = client(example_config, settings)
    assert save(api).status_code == 201
    assert save(api, "revolut").json()["key"] == "error.formatNameTaken"
    assert save(api, "Intesa Sanpaolo").json()["key"] == "error.formatNameTaken"
    assert save(api, "Other").json()["key"] == "error.formatHeaderTaken"
    assert save(api, "Bad", COLUMNS | {"amount": None}).json()["key"] == "error.badColumns"
