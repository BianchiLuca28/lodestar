"""The chat survives interruptions (#256): Stop and a closed page stop the agent, a question
left by a restart is shown as interrupted, and a thread answers one question at a time."""

import asyncio
import datetime as dt
import json
import re
import threading
from collections.abc import Iterator
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, AIMessageChunk

from lodestar.adapters.db.chat_threads_repo import ChatThreadRepository
from lodestar.ai.graphs.react import Cancelled
from lodestar.api.streaming import AgentRuns, agent_stream


class Scripted(GenericFakeChatModel):
    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        return self

    def stream(self, input: Any, *args: Any, **kwargs: Any) -> Iterator[Any]:  # noqa: A002
        message: AIMessage = next(self.messages)
        for word in re.findall(r"\S+\s*", str(message.content)):
            yield AIMessageChunk(content=word)


class Held(Scripted):
    """Streams one word, then waits until released: an answer still being written."""

    started: Any = None
    release: Any = None

    def stream(self, input: Any, *args: Any, **kwargs: Any) -> Iterator[Any]:  # noqa: A002
        yield AIMessageChunk(content="Un ")
        self.started.set()
        self.release.wait(5)
        yield AIMessageChunk(content="momento.")


def held() -> Held:
    return Held(messages=iter([]), started=threading.Event(), release=threading.Event())


def lines(text: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in text.splitlines() if line]


def new_thread(client: TestClient) -> str:
    response = client.post("/api/chat/threads")
    assert response.status_code == 201
    thread_id: str = response.json()["id"]
    return thread_id


def asked(app: FastAPI, thread_id: str, question: str) -> None:
    ChatThreadRepository(app.state.engine).asked(thread_id, question, dt.datetime.now(dt.UTC))


def test_an_answered_question_leaves_nothing_pending(app: FastAPI) -> None:
    app.state.chat_model = Scripted(messages=iter([AIMessage("Ciao!")]))
    with TestClient(app) as client:
        thread_id = new_thread(client)
        response = client.post("/api/chat/ask", json={"question": "Ciao?", "thread_id": thread_id})
        assert response.headers["x-accel-buffering"] == "no"
        assert lines(response.text)[-1]["type"] == "answer"
        detail = client.get(f"/api/chat/threads/{thread_id}").json()
    assert detail["pending"] is None
    assert [t["question"] for t in detail["turns"]] == ["Ciao?"]


def test_a_question_left_by_a_restart_is_shown_as_interrupted(app: FastAPI) -> None:
    with TestClient(app) as client:
        thread_id = new_thread(client)
        # The backend stopped after saving the question and before the answer.
        asked(app, thread_id, "Quanto ho speso?")
        detail = client.get(f"/api/chat/threads/{thread_id}").json()
    assert detail["pending"]["question"] == "Quanto ho speso?"
    assert detail["pending"]["running"] is False


def test_a_failed_answer_leaves_the_question_interrupted(app: FastAPI) -> None:
    class Down(Scripted):
        def stream(self, input: Any, *args: Any, **kwargs: Any) -> Iterator[Any]:  # noqa: A002
            raise ConnectionError("refused")

        def invoke(self, input: Any, *args: Any, **kwargs: Any) -> Any:  # noqa: A002
            raise ConnectionError("refused")

    app.state.chat_model = Down(messages=iter([]))
    with TestClient(app) as client:
        thread_id = new_thread(client)
        response = client.post("/api/chat/ask", json={"question": "Ciao?", "thread_id": thread_id})
        assert lines(response.text)[-1] == {"type": "error", "key": "error.modelUnavailable"}
        detail = client.get(f"/api/chat/threads/{thread_id}").json()
    assert detail["pending"] == {"question": "Ciao?", "asked_at": detail["pending"]["asked_at"],
                                 "running": False}  # fmt: skip


def test_a_second_question_while_the_thread_answers_gets_409(app: FastAPI) -> None:
    model = held()
    app.state.chat_model = model
    with TestClient(app) as client:
        thread_id = new_thread(client)
        first: dict[str, Any] = {}

        def ask_first() -> None:
            first["response"] = client.post(
                "/api/chat/ask", json={"question": "Primo?", "thread_id": thread_id}
            )

        worker = threading.Thread(target=ask_first)
        worker.start()
        assert model.started.wait(5)
        running = client.get(f"/api/chat/threads/{thread_id}").json()["pending"]
        second = client.post("/api/chat/ask", json={"question": "Secondo?", "thread_id": thread_id})
        model.release.set()
        worker.join(5)
    assert running == {"question": "Primo?", "asked_at": running["asked_at"], "running": True}
    assert second.status_code == 409
    assert second.json()["key"] == "error.chatBusy"
    assert lines(first["response"].text)[-1]["type"] == "answer"


def test_a_new_question_replaces_an_interrupted_one(app: FastAPI) -> None:
    app.state.chat_model = Scripted(messages=iter([AIMessage("Ecco.")]))
    with TestClient(app) as client:
        thread_id = new_thread(client)
        asked(app, thread_id, "Vecchia?")
        client.post("/api/chat/ask", json={"question": "Nuova?", "thread_id": thread_id})
        detail = client.get(f"/api/chat/threads/{thread_id}").json()
    assert detail["pending"] is None
    assert [t["question"] for t in detail["turns"]] == ["Nuova?"]


# The stream helper: a closed connection stops the agent


def test_closing_the_stream_cancels_the_work_and_frees_the_thread() -> None:
    runs = AgentRuns()
    cancel = runs.start("t1")
    stopped = threading.Event()

    def work(put: Any) -> None:
        put(b'{"type":"token","text":"Un "}\n')
        while not cancel.is_set():  # the agent's loop, checking the flag
            cancel.wait(0.01)
        stopped.set()
        raise Cancelled

    response = agent_stream(work, cancel, done=lambda: runs.finish("t1", cancel))
    assert response.headers["x-accel-buffering"] == "no"

    async def read_one_then_close() -> bytes:
        body = response.body_iterator
        first: bytes = await body.__anext__()  # type: ignore[attr-defined]
        await body.aclose()  # type: ignore[attr-defined]
        return first

    assert asyncio.run(read_one_then_close()) == b'{"type":"token","text":"Un "}\n'
    assert stopped.wait(2)
    for _ in range(100):  # the worker's last step frees the thread
        if not runs.running("t1"):
            break
        threading.Event().wait(0.01)
    assert not runs.running("t1")


def test_a_thread_already_running_cannot_start_again() -> None:
    runs = AgentRuns()
    cancel = runs.start("t1")
    try:
        runs.start("t1")
        raise AssertionError("expected Conflict")
    except Exception as exc:  # noqa: BLE001
        assert getattr(exc, "key", None) == "error.chatBusy"
    runs.finish("t1", cancel)
    runs.finish("t1", runs.start("t1"))


def test_the_plan_stream_is_not_buffered_by_nginx(app: FastAPI) -> None:
    class Plain(Scripted):
        def invoke(self, input: Any, *args: Any, **kwargs: Any) -> Any:  # noqa: A002
            return AIMessage("Va bene.")

    app.state.plan_chat = Plain(messages=iter([]))
    with TestClient(app) as client:
        response = client.post("/api/plan/ask", json={"question": "Come va?"})
    assert response.headers["x-accel-buffering"] == "no"
    assert lines(response.text)[-1]["type"] == "answer"


def test_an_interview_reply_waiting_on_the_model_does_not_hold_up_the_chat(app: FastAPI) -> None:
    app.state.chat_model = Scripted(messages=iter([AIMessage("Ciao!")]))
    with TestClient(app) as client:
        interview_busy = app.state.plan_interview._lock  # held while its model answers
        with interview_busy:
            response = client.post("/api/chat/ask", json={"question": "Ciao?"})
        assert lines(response.text)[-1]["type"] == "answer"
