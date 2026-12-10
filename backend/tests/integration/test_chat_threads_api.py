"""Chat threads (#188): kept between questions and restarts, listed, renamed, deleted."""

import json
import re
import sqlite3
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage, ToolMessage

from lodestar.adapters.embeddings import HashingEmbedder
from lodestar.config.models import AppConfig
from lodestar.config.settings import Settings
from lodestar.main import create_app


class Scripted(GenericFakeChatModel):
    seen: list[list[BaseMessage]] = []

    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        return self

    def stream(self, input: Any, *args: Any, **kwargs: Any) -> Iterator[Any]:  # noqa: A002
        self.seen.append(list(input))
        message: AIMessage = next(self.messages)
        for word in re.findall(r"\S+\s*", str(message.content)):
            yield AIMessageChunk(content=word)
        chunks = [{"name": c["name"], "args": json.dumps(c["args"]), "id": c["id"], "index": i}
                  for i, c in enumerate(message.tool_calls)]  # fmt: skip
        yield AIMessageChunk(content="", tool_call_chunks=chunks)


def scripted(*replies: AIMessage) -> Scripted:
    return Scripted(messages=iter(replies), seen=[])


def call(name: str, n: int = 0, **args: Any) -> AIMessage:
    return AIMessage("", tool_calls=[{"name": name, "args": args, "id": f"id-{name}-{n}"}])


def ask(client: TestClient, question: str, thread: str | None = None) -> list[dict[str, Any]]:
    body: dict[str, Any] = {"question": question}
    if thread is not None:
        body["thread_id"] = thread
    response = client.post("/api/chat/ask", json=body)
    assert response.status_code == 200, response.text
    return [json.loads(line) for line in response.text.splitlines() if line]


def test_a_question_without_a_thread_opens_one_titled_by_the_question(app: FastAPI) -> None:
    app.state.chat_model = scripted(AIMessage("In generale, ciao."))
    client = TestClient(app)

    got = ask(client, "Quanto ho speso   a novembre?")

    assert got[0]["type"] == "thread"
    thread = got[0]["id"]
    [listed] = client.get("/api/chat/threads").json()
    assert (listed["id"], listed["title"]) == (thread, "Quanto ho speso a novembre?")
    detail = client.get(f"/api/chat/threads/{thread}").json()
    [turn] = detail["turns"]
    assert turn["question"] == "Quanto ho speso   a novembre?" and turn["verified"] is True
    assert turn["text"].endswith("In generale, ciao.") and turn["general"] is True


def test_a_follow_up_sees_the_earlier_turn_also_after_a_restart(
    app: FastAPI, example_config: AppConfig, settings: Settings
) -> None:
    app.state.chat_model = scripted(
        call("query_ledger", text="pizza"), AIMessage("Non trovo spese per la pizza.")
    )
    thread = ask(TestClient(app), "Quanto ho speso in pizza?")[0]["id"]

    restarted = create_app(example_config, settings, HashingEmbedder())  # same database
    model = scripted(AIMessage("Come detto, nessuna spesa per la pizza."))
    restarted.state.chat_model = model
    got = ask(TestClient(restarted), "E a ottobre?", thread)

    assert got[0] == {"type": "thread", "id": thread}
    sent = model.seen[0]
    assert "Quanto ho speso in pizza?" in [str(m.content) for m in sent]
    assert "Non trovo spese per la pizza." in [str(m.content) for m in sent]
    assert any(isinstance(m, ToolMessage) for m in sent)  # the earlier tool result, still in view
    assert len(TestClient(restarted).get(f"/api/chat/threads/{thread}").json()["turns"]) == 2


def test_a_long_thread_is_trimmed_to_the_history_budget(app: FastAPI) -> None:
    budget = app.state.config.settings.chat_agent.model_copy(update={"history_tokens": 500})
    settings = app.state.config.settings.model_copy(update={"chat_agent": budget})
    app.state.config = app.state.config.model_copy(update={"settings": settings})
    client = TestClient(app)
    thread = client.post("/api/chat/threads").json()["id"]
    for n in range(4):
        app.state.chat_model = scripted(
            call("get_rule_status", n), AIMessage(f"Risposta {n}: " + "parola " * 100)
        )
        ask(client, f"Domanda {n}?", thread)

    model = scripted(AIMessage("Ultima."))
    app.state.chat_model = model
    ask(client, "Domanda finale?", thread)

    sent = [m for m in model.seen[0][1:]]  # without the system prompt
    texts = [str(m.content) for m in sent]
    assert texts[-1] == "Domanda finale?"  # the current question is always there
    assert not any(isinstance(m, ToolMessage) for m in sent[:-3])  # old tool results went first
    assert "Domanda 0?" not in texts  # then the oldest turns
    assert len(client.get(f"/api/chat/threads/{thread}").json()["turns"]) == 5  # all still shown


def test_threads_are_renamed_listed_newest_first_and_deleted_whole(
    app: FastAPI, settings: Settings
) -> None:
    client = TestClient(app)
    app.state.chat_model = scripted(AIMessage("In generale, sì."))
    first = ask(client, "Prima domanda?")[0]["id"]
    second = client.post("/api/chat/threads").json()
    assert second["title"] is None
    app.state.chat_model = scripted(AIMessage("In generale, no."))
    ask(client, "Seconda domanda?", second["id"])

    assert [t["id"] for t in client.get("/api/chat/threads").json()] == [second["id"], first]
    renamed = client.patch(f"/api/chat/threads/{first}", json={"title": "Pizza"})
    assert renamed.status_code == 200 and renamed.json()["title"] == "Pizza"
    assert client.patch(f"/api/chat/threads/{first}", json={"title": ""}).status_code == 422

    assert client.delete(f"/api/chat/threads/{first}").status_code == 204
    assert client.get(f"/api/chat/threads/{first}").status_code == 404
    assert [t["id"] for t in client.get("/api/chat/threads").json()] == [second["id"]]
    with sqlite3.connect(settings.data_dir / "lodestar.db") as conn:
        left = conn.execute("SELECT COUNT(*) FROM checkpoints WHERE thread_id = ?", (first,))
        assert left.fetchone() == (0,)


def test_an_unknown_thread_is_not_found(app: FastAPI) -> None:
    client = TestClient(app)
    unknown = {"question": "Ciao", "thread_id": "nope"}
    assert client.post("/api/chat/ask", json=unknown).status_code == 404
    assert client.get("/api/chat/threads/nope").status_code == 404
    assert client.patch("/api/chat/threads/nope", json={"title": "x"}).status_code == 404
    assert client.delete("/api/chat/threads/nope").status_code == 404


@pytest.fixture(autouse=True)
def _close(app: FastAPI) -> Iterator[None]:
    yield
    app.state.conversations.close()


def test_an_answers_steps_are_logged_per_thread_served_in_order_and_deleted_with_it(
    app: FastAPI, settings: Settings
) -> None:
    app.state.chat_model = scripted(
        call("query_ledger", date_from="2026-10-01"), AIMessage("Nessuna spesa trovata.")
    )
    client = TestClient(app)
    thread = ask(client, "Quanto ho speso a ottobre?")[0]["id"]
    [turn] = client.get(f"/api/chat/threads/{thread}").json()["turns"]
    question_id = turn["question_id"]
    assert question_id

    steps = client.get(f"/api/chat/threads/{thread}/steps/{question_id}").json()

    assert [s["step"] for s in steps] == ["question", "model", "tool", "model", "check", "answer"]
    assert steps[0]["question"] == "Quanto ho speso a ottobre?"
    tool = steps[2]
    assert (tool["name"], tool["args"]["date_from"]) == ("query_ledger", "2026-10-01")
    assert tool["result_chars"] > 0 and "ms" in tool
    assert "finish" in steps[1] and "input_tokens" in steps[1] and "output_tokens" in steps[1]
    assert steps[-1]["verified"] is True and steps[-1]["ms"] >= 0
    assert all(s["at"] for s in steps)
    log = settings.data_dir / "logs" / "chat_agent.jsonl"
    assert "<tool_result" not in log.read_text(encoding="utf-8")  # results are never logged
    assert '"totals"' not in log.read_text(encoding="utf-8")

    unknown = client.get(f"/api/chat/threads/{thread}/steps/nope")
    assert unknown.status_code == 200 and unknown.json() == []
    assert client.get(f"/api/chat/threads/other/steps/{question_id}").status_code == 404

    app.state.chat_model = scripted(AIMessage("In generale, ciao."))
    other = ask(client, "Ciao")[0]["id"]
    assert client.delete(f"/api/chat/threads/{thread}").status_code == 204
    text = log.read_text(encoding="utf-8")
    assert thread not in text and "Quanto ho speso a ottobre?" not in text
    assert other in text  # the other conversation's steps stay


def test_langchain_tracing_is_off_whatever_the_environment(
    example_config: AppConfig, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os

    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "true")

    create_app(example_config, settings, HashingEmbedder()).state.conversations.close()

    assert os.environ["LANGSMITH_TRACING"] == "false"
    assert os.environ["LANGCHAIN_TRACING_V2"] == "false"
