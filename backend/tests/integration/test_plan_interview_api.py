"""The plan interview's API (#196): start, answer in words, accept, skip, back, start over, the
model off, a whole interview ending in Piano's proposal, and a first start without config/.
Always on copies of config.example, never the real folder."""

import datetime as dt
import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from conftest import ModelOff, NoPrices
from lodestar.adapters.embeddings import HashingEmbedder
from lodestar.api.instruments import get_today
from lodestar.config.first_start import MARKER
from lodestar.config.loader import load_config
from lodestar.config.settings import Settings
from lodestar.main import create_app
from plan_proposals import marta

EXAMPLE = Path(__file__).parents[3] / "config.example"


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    copy = tmp_path / "config"
    shutil.copytree(EXAMPLE, copy)
    return copy


@pytest.fixture
def client(app: FastAPI, folder: Path) -> TestClient:
    app.state.config = load_config(folder)
    app.state.config_dir = folder
    app.dependency_overrides[get_today] = lambda: dt.date(2026, 12, 11)
    return TestClient(app)


def says(app: FastAPI, *replies: dict[str, Any]) -> None:
    messages = [AIMessage(json.dumps(r)) for r in replies]
    app.state.chat_model = GenericFakeChatModel(messages=iter(messages))


def answer(outcome: str, **slots: str) -> dict[str, Any]:
    return {"outcome": outcome, "values": [{"slot": k, "text": v} for k, v in slots.items()]}


def step(client: TestClient, action: str, text: str | None = None) -> Any:
    """One step on the question shown now: its id goes with it (#257)."""
    current = client.get("/api/plan/interview").json()["question"]
    body: dict[str, Any] = {"question_id": current["id"] if current else None}
    if text is not None:
        body["text"] = text
    return client.post(f"/api/plan/interview/{action}", json=body)


def test_before_starting_there_is_no_interview(client: TestClient) -> None:
    out = client.get("/api/plan/interview").json()
    assert out["status"] == "none" and out["question"] is None and out["example_plan"] is False


def test_one_question_at_a_time_with_codes_suggestion(app: FastAPI, client: TestClient) -> None:
    first = client.post("/api/plan/interview/start").json()
    assert first["status"] == "asking" and first["question"]["id"] == "name"
    assert first["question"]["suggestion"] is None and first["answered"] == 0
    says(app, answer("answer", name="Marta"))
    out = step(client, "answer", "Sono Marta").json()
    q = out["question"]
    assert q["id"] == "net_income" and out["answered"] == 1
    assert out["transcript"][-1] == {"question": "name", "answer": "Sono Marta",
                                     "outcome": "answered", "reason": None,
                                     "value": [{"name": "name", "kind": "text",
                                                "value": "Marta"}]}  # fmt: skip
    # a fresh database has no ledger yet: no income to suggest
    assert q["suggestion"] is None


def test_skip_only_for_optional_questions_and_back_reopens(client: TestClient) -> None:
    client.post("/api/plan/interview/start")
    refused = step(client, "skip").json()
    assert refused["question"]["retry"] == {"reason": "required", "params": []}
    back = step(client, "back").json()
    assert back["question"]["id"] == "name"


def test_the_model_off_is_a_503_and_buttons_still_work(app: FastAPI, client: TestClient) -> None:
    client.post("/api/plan/interview/start")
    app.state.chat_model = ModelOff(messages=iter([]))
    off = step(client, "answer", "Marta")
    assert off.status_code == 503 and off.json()["key"] == "error.modelUnavailable"
    assert client.get("/api/plan/interview").json()["question"]["id"] == "name"


def test_start_over_forgets_the_answers(app: FastAPI, client: TestClient) -> None:
    client.post("/api/plan/interview/start")
    says(app, answer("answer", name="Marta"))
    step(client, "answer", "Marta")
    assert client.delete("/api/plan/interview").json()["status"] == "none"
    assert client.post("/api/plan/interview/start").json()["question"]["id"] == "name"


WORDS: dict[str, tuple[str, dict[str, Any]]] = {
    "name": ("Marta Esempio", answer("answer", name="Marta Esempio")),
    "net_income": ("2.150 al mese", answer("answer", amount="2.150")),
    "essential_spending": ("circa 1.500", answer("answer", amount="1.500")),
    "house_date": ("giugno 2031", answer("answer", date="giugno 2031")),
    "house_target": ("22.000", answer("answer", amount="22.000")),
    "p3_today": ("2.000", answer("answer", amount="2.000")),
    "p3_cash": ("400", answer("answer", amount="400")),
    "bond_1": ("BTP-01GN31 IT0000000AA1 01/06/2031",
               answer("answer", name="BTP-01GN31", isin="IT0000000AA1", maturity="01/06/2031")),
    "bond_2": ("Bund-15FB31 DE0000000BB2 15/02/2031",
               answer("answer", name="Bund-15FB31", isin="DE0000000BB2", maturity="15/02/2031")),
    "discretionary_cap": ("550", answer("answer", amount="550")),
}  # fmt: skip


def test_a_whole_interview_ends_in_the_proposal_on_piano(
    app: FastAPI, client: TestClient, folder: Path
) -> None:
    out = client.post("/api/plan/interview/start").json()
    while out["status"] == "asking":
        q = out["question"]
        assert q["retry"] is None, (q["id"], q["retry"])
        if q["id"] in WORDS:
            text, reply = WORDS[q["id"]]
            says(app, reply)
            out = step(client, "answer", text).json()
        elif q["suggestion"] is not None:
            out = step(client, "accept").json()
        else:
            out = step(client, "skip").json()
    assert out["status"] == "done" and out["answered"] == out["total"]
    proposal = client.get("/api/plan/proposal").json()
    assert proposal["id"] == out["proposal_id"] and proposal["problems"] == []
    assert proposal["proposal"]["profile"]["name"] == "Marta Esempio"
    assert client.post("/api/plan/proposal/apply").status_code == 200
    assert "Marta Esempio" in (folder / "plan.md").read_text(encoding="utf-8")


def test_a_first_start_without_config_copies_the_example_and_flags_it(tmp_path: Path) -> None:
    folder = tmp_path / "config"
    settings = Settings(llm_base_url="http://llm.test:11434", data_dir=tmp_path / "data",
                        knowledge_dir=tmp_path / "knowledge")  # fmt: skip
    app = create_app(None, settings, HashingEmbedder(),
                     {"yfinance": NoPrices(), "borsa_italiana": NoPrices()},
                     chat=ModelOff(messages=iter([])), config_dir=folder)  # fmt: skip
    assert (folder / "settings.yaml").exists() and (folder / MARKER).exists()
    assert (folder / "bank").is_dir()  # folders come too
    client = TestClient(app)
    assert client.get("/api/config").json()["example_plan"] is True
    assert client.get("/api/plan/interview").json()["example_plan"] is True
    client.post("/api/plan/proposal", json=marta().model_dump(mode="json"))
    assert client.post("/api/plan/proposal/apply").status_code == 200
    assert client.get("/api/config").json()["example_plan"] is False


def test_an_existing_config_is_never_overwritten(tmp_path: Path, folder: Path) -> None:
    before = (folder / "settings.yaml").read_bytes()
    settings = Settings(llm_base_url="http://llm.test:11434", data_dir=tmp_path / "data",
                        knowledge_dir=tmp_path / "knowledge")  # fmt: skip
    create_app(None, settings, HashingEmbedder(),
               {"yfinance": NoPrices(), "borsa_italiana": NoPrices()},
               chat=ModelOff(messages=iter([])), config_dir=folder)  # fmt: skip
    assert (folder / "settings.yaml").read_bytes() == before and not (folder / MARKER).exists()
