"""Imported bank lines get a suggested category in the background (issue #137)."""

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, BaseMessage

from lodestar.adapters.embeddings import HashingEmbedder
from lodestar.config.models import AppConfig
from lodestar.config.settings import Settings
from lodestar.main import create_app

ROOT = Path(__file__).parents[3]
INTESA = ROOT / "config.example" / "bank" / "intesa_lista_operazioni.xlsx"
URL = "/api/bank-imports"

# What the fake model answers, by a word of the movement it is asked about.
PICKS = {
    "Coop": ("🥦 Spesa", "Supermercato"),
    "Trattoria": ("🍝 Ristoranti", "Trattoria"),
    "Bar Pasticceria": ("🍝 Ristoranti", "Caffè"),
    "Affitto": ("🏡 Affitto", "Canone"),
    "Luce e Gas": ("💡 Bollette", "Luce"),
}


class ByDescription(GenericFakeChatModel):
    """Answers each movement from PICKS, or "nothing fits"; keeps every request it saw."""

    requests: list[str] = []
    calls: int = 0

    def invoke(self, input: Any, *args: Any, **kwargs: Any) -> Any:  # noqa: A002
        messages: list[BaseMessage] = list(input)
        request = str(messages[1].content)
        self.requests.append(request)
        self.calls += 1
        pick = next((p for word, p in PICKS.items() if word in request), (None, None))
        return AIMessage(content=json.dumps({"category": pick[0], "subcategory": pick[1]}))


class Switch(ByDescription):
    """A model server that can be off."""

    down: bool = True
    refused: int = 0

    def invoke(self, input: Any, *args: Any, **kwargs: Any) -> Any:  # noqa: A002
        if self.down:
            self.refused += 1
            raise ConnectionError("connection refused")
        return super().invoke(input, *args, **kwargs)


def make_app(config: AppConfig, settings: Settings, model: GenericFakeChatModel) -> FastAPI:
    return create_app(config, settings, HashingEmbedder(), {}, chat=model)


def upload(client: TestClient) -> Any:
    params = {"account": "Banca Aurora", "file_name": "lista.xlsx"}
    response = client.post(URL, params=params, content=INTESA.read_bytes())
    assert response.status_code == 201, response.text
    return response.json()


def pending(client: TestClient) -> list[dict[str, Any]]:
    drafts: list[dict[str, Any]] = client.get("/api/drafts", params={"status": "pending"}).json()
    return drafts


def by_note(drafts: list[dict[str, Any]], word: str) -> dict[str, Any]:
    return next(d for d in drafts if word in d["lines"][0]["note"])


def test_imported_lines_arrive_with_a_suggested_category(
    example_config: AppConfig, settings: Settings
) -> None:
    model = ByDescription(messages=iter([]), requests=[])
    client = TestClient(make_app(example_config, settings, model))
    report = upload(client)
    assert report["drafts_created"] == 14  # the report itself is unchanged

    drafts = pending(client)
    assert model.calls == 14  # one call per new draft
    coop = by_note(drafts, "Coop")
    assert (coop["lines"][0]["category"], coop["lines"][0]["subcategory"]) == (
        "🥦 Spesa",
        "Supermercato",
    )
    assert coop["categorising"] is False and coop["review_notes"] == []
    assert coop["version"] == 2  # the suggestion is a new version, by the AI
    detail = client.get(f"/api/drafts/{coop['id']}").json()
    assert [v["author"] for v in detail["versions"]] == ["ai", "ai"]

    # The model saw the bank's category and the direction.
    coop_request = next(r for r in model.requests if "Coop" in r)
    assert "Generi alimentari e supermercato" in coop_request
    assert "money out of Banca Aurora" in coop_request

    # Nothing fits: empty category with a note, out of the queue.
    phone = by_note(drafts, "Ricarica Telefonica")
    assert phone["lines"][0]["category"] == ""
    assert phone["categorising"] is False
    assert [n["code"] for n in phone["review_notes"]] == ["category_not_suggested"]


def test_with_the_model_down_the_import_works_and_lines_wait_with_a_note(
    example_config: AppConfig, settings: Settings
) -> None:
    model = Switch(messages=iter([]), requests=[])
    app = make_app(example_config, settings, model)
    client = TestClient(app)
    report = upload(client)
    assert report["drafts_created"] == 14

    drafts = pending(client)
    assert {d["lines"][0]["category"] for d in drafts} == {""}
    assert all(d["categorising"] for d in drafts)
    assert all([n["code"] for n in d["review_notes"]] == ["model_down"] for d in drafts)
    assert model.refused == 1  # it stopped at the first failure: no 14 timeouts in a row

    model.down = False  # Ollama is back: the next run fills them in
    assert app.state.suggester.run() == 14
    coop = by_note(pending(client), "Coop")
    assert coop["lines"][0]["category"] == "🥦 Spesa"
    assert (coop["categorising"], coop["review_notes"]) == (False, [])


def test_a_line_the_user_edits_first_keeps_the_user_s_choice(
    example_config: AppConfig, settings: Settings
) -> None:
    model = Switch(messages=iter([]), requests=[])
    app = make_app(example_config, settings, model)
    client = TestClient(app)
    upload(client)
    coop = by_note(pending(client), "Coop")
    [line] = coop["lines"]
    mine = {**line, "category": "❓ Varie", "subcategory": None}
    mine.pop("possible_duplicates", None)
    edited = client.put(f"/api/drafts/{coop['id']}/lines", json={"lines": [mine]})
    assert edited.status_code == 200, edited.text
    assert edited.json()["categorising"] is False  # out of the queue

    model.down = False
    assert app.state.suggester.run() == 13  # the other lines only
    after = client.get(f"/api/drafts/{coop['id']}").json()
    assert after["lines"][0]["category"] == "❓ Varie"
    assert [v["author"] for v in after["versions"]] == ["ai", "user"]


def test_similar_past_lines_are_searched_by_what_the_line_was_for(
    example_config: AppConfig, settings: Settings
) -> None:
    model = Switch(messages=iter([]), requests=[])
    app = make_app(example_config, settings, model)
    queries: list[str] = []
    real = app.state.suggester

    def nearest(text: str) -> list[Any]:
        queries.append(text)
        return []

    real.retriever = nearest
    client = TestClient(app)
    upload(client)
    model.down = False
    real.run()
    assert "Trattoria Da Nello Bologna" in queries  # the merchant, not the card's preamble
    assert "libreria-online.eu" in queries  # a generic POS payment: what the details say
