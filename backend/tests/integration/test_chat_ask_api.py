"""POST /api/chat/ask (#187): the chat agent over the real tools and the knowledge index, on
config.example and a fresh database, with a scripted streaming model. NDJSON events."""

import datetime as dt
import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, AIMessageChunk

from lodestar.api.instruments import get_today
from lodestar.config.settings import Settings


class Scripted(GenericFakeChatModel):
    """Streams the scripted replies in words, tool calls as chunks (as ChatOpenAI does)."""

    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        return self

    def stream(self, input: Any, *args: Any, **kwargs: Any) -> Iterator[Any]:  # noqa: A002
        message: AIMessage = next(self.messages)
        for word in re.findall(r"\S+\s*", str(message.content)):
            yield AIMessageChunk(content=word)
        chunks = [{"name": c["name"], "args": json.dumps(c["args"]), "id": c["id"], "index": i}
                  for i, c in enumerate(message.tool_calls)]  # fmt: skip
        yield AIMessageChunk(content="", tool_call_chunks=chunks)


class Down(GenericFakeChatModel):
    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        return self

    def stream(self, input: Any, *args: Any, **kwargs: Any) -> Iterator[Any]:  # noqa: A002
        raise ConnectionError("refused")

    def invoke(self, input: Any, *args: Any, **kwargs: Any) -> Any:  # noqa: A002
        raise ConnectionError("refused")


def call(name: str, **args: Any) -> AIMessage:
    return AIMessage("", tool_calls=[{"name": name, "args": args, "id": f"id-{name}"}])


def events(client: TestClient, question: str) -> list[dict[str, Any]]:
    response = client.post("/api/chat/ask", json={"question": question})
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/x-ndjson")
    return [json.loads(line) for line in response.text.splitlines() if line]


def course(app: FastAPI, settings: Settings) -> None:
    folder: Path = settings.knowledge_dir
    folder.mkdir()
    (folder / "note.md").write_text(
        "# Fondo emergenza\n\nDa tre a sei mensilità di spese essenziali.\n", encoding="utf-8"
    )
    app.state.knowledge.sync(folder)


def test_a_course_question_streams_progress_tokens_then_the_cited_answer(
    app: FastAPI, settings: Settings, tmp_path: Path
) -> None:
    course(app, settings)
    app.state.chat_model = Scripted(messages=iter([
        call("search_knowledge", query="fondo emergenza"),
        AIMessage("Da tre a sei mensilità [fonte: K1]."),
    ]))  # fmt: skip
    app.dependency_overrides[get_today] = lambda: dt.date(2026, 12, 10)

    got = events(TestClient(app), "Quanto deve essere grande il fondo emergenza?")

    assert got[0]["type"] == "thread"  # a new thread for a question without one (#188)
    assert got[1] == {"type": "progress", "tool": "search_knowledge"}
    tokens = "".join(e["text"] for e in got if e["type"] == "token")
    assert tokens == "Da tre a sei mensilità [fonte: K1]."
    answer = got[-1]
    assert answer["type"] == "answer" and answer["verified"] is True
    assert answer["text"].startswith("Da tre a sei mensilità [1].")
    assert answer["text"].endswith("non sono una consulenza finanziaria personalizzata.")
    [source] = answer["sources"]
    assert (source["n"], source["file"], source["pages"]) == (1, "note.md", None)
    assert source["section"] == "Fondo emergenza" and source["text"].startswith("Da tre a sei")
    assert answer["tools"] == ["search_knowledge"] and answer["general"] is False
    lines = (tmp_path / "data" / "logs" / "chat_agent.jsonl").read_text(encoding="utf-8")
    assert [json.loads(line)["step"] for line in lines.splitlines()][:3] == [
        "question", "model", "tool",
    ]  # fmt: skip


def test_ledger_rows_cited_come_back_with_their_dates(app: FastAPI) -> None:
    client = TestClient(app)
    created = client.post("/api/transactions", json={
        "date": "2026-11-03", "amount": "12.50", "from_account": "Banca Aurora",
        "category": "🍝 Ristoranti", "note": "Pizzeria",
    })  # fmt: skip
    assert created.status_code in (200, 201), created.text
    row_id = created.json()["id"]
    app.state.chat_model = Scripted(messages=iter([
        call("query_ledger", text="Pizzeria"),
        AIMessage(f"Il 3 novembre hai speso 12,50 € in pizzeria [movimento: {row_id}]."),
    ]))  # fmt: skip

    answer = events(client, "Quanto ho speso in pizzeria?")[-1]

    assert answer["verified"] is True
    assert answer["transactions"] == [{"id": row_id, "date": "2026-11-03", "amount": "12.50",
                                       "note": "Pizzeria"}]  # fmt: skip


def test_a_draft_that_fails_the_checks_is_reset_and_never_left_on_screen(app: FastAPI) -> None:
    timing = AIMessage("Aspetta che il mercato scenda prima di comprare.")
    app.state.chat_model = Scripted(messages=iter([timing, timing]))

    got = events(TestClient(app), "Compro adesso?")

    assert [e["type"] for e in got].count("reset") == 2
    assert got[-2]["type"] == "reset"
    assert got[-1] == {"type": "answer", "text": "", "verified": False,
                       "problem": "market_timing", "sources": [], "transactions": [],
                       "rules": [], "sections": [], "tools": [], "general": False,
                       "ledger": []}  # fmt: skip


def test_the_model_down_is_an_error_event(app: FastAPI) -> None:
    app.state.chat_model = Down(messages=iter([]))
    assert events(TestClient(app), "Ciao")[-1] == {
        "type": "error", "key": "error.modelUnavailable",
    }  # fmt: skip


def test_an_empty_or_too_long_question_is_rejected(app: FastAPI) -> None:
    client = TestClient(app)
    assert client.post("/api/chat/ask", json={"question": ""}).status_code == 422
    assert client.post("/api/chat/ask", json={"question": "x" * 1001}).status_code == 422
