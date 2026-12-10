"""POST /api/plan/ask (#170): the plan agent over the real tools, on config.example and a fresh
database, with a scripted chat model. The answer streams as newline-delimited JSON."""

import datetime as dt
import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage

from lodestar.api.instruments import get_today

ACCOUNT = "Banca Aurora"
CATEGORY = "🍝 Ristoranti"


class Scripted(GenericFakeChatModel):
    seen: list[list[BaseMessage]] = []

    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        return self

    def invoke(self, input: Any, *args: Any, **kwargs: Any) -> Any:  # noqa: A002
        self.seen.append(list(input))
        return super().invoke(input, *args, **kwargs)


def call(name: str, **args: Any) -> AIMessage:
    return AIMessage("", tool_calls=[{"name": name, "args": args, "id": f"id-{name}"}])


def events(client: TestClient, question: str) -> list[dict[str, Any]]:
    response = client.post("/api/plan/ask", json={"question": question})
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/x-ndjson")
    return [json.loads(line) for line in response.text.splitlines() if line]


def test_every_tool_reads_the_app_data_and_the_answer_streams_after_progress(
    app: FastAPI, tmp_path: Path
) -> None:
    model = Scripted(
        messages=iter([
            call("get_rule_status"),
            call("get_next_p3_order"),
            call("query_ledger", category="🍝 Ristoranti", limit=5),
            call("get_portfolio"),
            call("get_planned_expenses"),
            call("read_plan_section", section="5"),
            call("search_instruments", query="BTP"),
            AIMessage("Il tetto spese è 550,00 € [regola: discretionary_cap] [§5.6]."),
        ]),
        seen=[],
    )  # fmt: skip
    app.state.plan_chat = model
    app.dependency_overrides[get_today] = lambda: dt.date(2026, 11, 20)

    got = events(TestClient(app), "Cosa devo fare questo mese?")

    tools = ["get_rule_status", "get_next_p3_order", "query_ledger", "get_portfolio",
             "get_planned_expenses", "read_plan_section", "search_instruments"]  # fmt: skip
    assert got[:-1] == [{"type": "progress", "tool": t} for t in tools]
    answer = got[-1]
    assert answer["type"] == "answer" and answer["verified"] is True
    assert answer["tools"] == tools
    assert answer["rules"] == ["discretionary_cap"]
    assert answer["sections"] == ["5.6"]
    assert answer["text"].startswith("Il tetto spese è 550,00 € (§5.6).")
    assert answer["text"].endswith("non sono una consulenza finanziaria personalizzata.")
    # no tool failed: every result came back as data
    results = [m for m in model.seen[-1] if isinstance(m, ToolMessage)]
    assert len(results) == 7
    assert all(m.status == "success" and str(m.content).startswith("<tool_result") for m in results)
    # every step logged locally, without the tool results themselves
    lines = (tmp_path / "data" / "logs" / "plan_agent.jsonl").read_text(encoding="utf-8")
    steps = [json.loads(line) for line in lines.splitlines()]
    assert [s["step"] for s in steps].count("tool") == 7
    assert all("question_id" in s for s in steps)
    assert "550" not in "".join(json.dumps(s.get("args", {})) for s in steps)


def test_a_model_that_is_down_gives_a_clear_error(app: FastAPI) -> None:
    # conftest's chat model is off: it raises like a server that does not answer
    got = events(TestClient(app), "Cosa devo fare questo mese?")
    assert got == [{"type": "error", "key": "error.modelUnavailable"}]


def test_an_empty_question_is_refused(app: FastAPI) -> None:
    response = TestClient(app).post("/api/plan/ask", json={"question": ""})
    assert response.status_code == 422


def test_query_ledger_totals_come_from_code_and_ground_the_answer(app: FastAPI) -> None:
    client = TestClient(app)
    for amount in ("12.50", "7.25"):
        line = {"date": "2026-11-10", "amount": amount, "from_account": ACCOUNT,
                "category": CATEGORY}  # fmt: skip
        assert client.post("/api/transactions", json=line).status_code == 201
    bought = {"date": "2026-11-12", "amount": "500.00", "from_account": ACCOUNT,
              "category": "📊 Investimenti"}  # fmt: skip
    assert client.post("/api/transactions", json=bought).status_code == 201
    model = Scripted(
        messages=iter([
            call("query_ledger", category="ristoranti", date_from="2026-11-01"),  # no emoji
            AIMessage("", tool_calls=[{"name": "query_ledger", "id": "id-month",
                                       "args": {"date_from": "2026-11-01",
                                                "date_to": "2026-11-30"}}]),
            AIMessage("A novembre hai speso 19,75 € in 2 righe."),
        ]),
        seen=[],
    )  # fmt: skip
    app.state.plan_chat = model
    app.dependency_overrides[get_today] = lambda: dt.date(2026, 11, 20)

    answer = events(client, "Quanto ho speso a novembre?")[-1]

    assert answer["verified"] is True

    def result_of(message: Any) -> Any:
        return json.loads(str(message.content).split("\n", 1)[1].rsplit("\n", 1)[0])

    result = result_of(model.seen[-2][-1])
    assert result["count"] == 2
    zero = {"income": "0.00", "transfer": "0.00", "uncounted_expense": "0.00",
            "uncounted_income": "0.00"}  # fmt: skip
    assert result["totals"] == {"expense": "19.75", **zero}
    assert result["filters"] == {"category": CATEGORY, "date_from": "2026-11-01"}
    assert [r["amount"] for r in result["rows"]] == ["7.25", "12.50"]  # newest first
    month = result_of(model.seen[-1][-1])  # the month as Panoramica counts it (#203)
    assert month["totals"]["expense"] == "19.75"
    assert month["totals"]["uncounted_expense"] == "500.00"  # the investment, apart
