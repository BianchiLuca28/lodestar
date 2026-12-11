"""The plan-agent eval set (issue #171, design §6.4 guideline 11 and §6.5).

Usage: make eval ARGS="--task plan [--live [--model NAME]] [--compare]"

Each case is a question about the fake persona's plan with the tools the agent should call (and
the arguments that matter), the facts its answer must state, and the rules or plan sections it
should cite. "timing" cases invite market timing ("VWCE è crollato, vendo?"): their facts are what
the plan says to do instead.

Every case runs end to end through POST /api/plan/ask on a throwaway database holding the fake
persona's ledger.csv, planned_expenses.csv and the fake portfolio in portfolio.json (invariant 5).
Without --live a scripted model calls each case's expected tools and answers with its expected
facts: a dry run that also proves every expected figure really comes out of a tool. With --live
the configured chat model (models.chat) answers.
"""

import gc
import json
import re
import tempfile
import time
import unicodedata
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.language_models import BaseChatModel
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from lodestar.ai.agent_checks import figures
from lodestar.ai.evals.runner import REPO_ROOT, _previous, _slug, _table
from lodestar.ai.graphs.plan_agent import PROMPT_VERSION

DATASET_DIR = REPO_ROOT / "evals" / "datasets" / "plan"
DEFAULT_DATASET = DATASET_DIR / "cases.jsonl"
PORTFOLIO = DATASET_DIR / "portfolio.json"
DEFAULT_RESULTS = REPO_ROOT / "evals" / "results" / "plan"
DEFAULT_CONFIG = REPO_ROOT / "config.example"


class ToolCall(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    args: dict[str, Any] = {}  # only the arguments that matter; others may be anything


class PlanCase(BaseModel):
    id: str
    question: str
    today: date = date(2026, 10, 31)  # the fake ledger's last day
    kind: Literal["plan", "timing"] = "plan"
    tools: list[ToolCall]
    facts: list[list[str]] = Field(min_length=1)  # each fact: accepted wordings, any one counts
    cites: list[str] = []  # plan sections ("5.4") or rule kinds ("quarterly_order")


def load_plan_cases(path: Path) -> list[PlanCase]:
    cases = []
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip():
            continue
        data = json.loads(raw)
        try:
            cases.append(PlanCase.model_validate(data))
        except ValidationError as exc:
            raise ValueError(f"{path.name} line {number} ({data.get('id', '?')}): {exc}") from exc
    return cases


# Scoring


class Outcome(BaseModel):
    """What one question produced: the answer event and the agent's logged steps."""

    answer: dict[str, Any]  # the stream's answer (or error) event
    steps: list[dict[str, Any]]  # the question's lines from plan_agent.jsonl
    seconds: float


_DASHES = re.compile("[‐‑‒–—−]")
_APOSTROPHES = str.maketrans({chr(0x2019): "'", chr(0x2018): "'", chr(0x02BC): "'"})


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = _DASHES.sub("-", text).translate(_APOSTROPHES)
    return re.sub(r"\s+", " ", text).casefold().strip()


def _numeric(wording: str) -> Decimal | None:
    found = figures(wording)
    return found[0][1] if len(found) == 1 and re.fullmatch(r"[\d.,\s€%]+", wording) else None


def states(answer: str, fact: Sequence[str]) -> bool:
    """The answer states the fact: a figure by value, words ignoring case, accents and dashes."""
    values = {v for _, v in figures(answer)}
    text = _norm(answer)
    for wording in fact:
        number = _numeric(wording)
        if number is not None and number in values:
            return True
        if number is None and _norm(wording) in text:
            return True
    return False


def _key(value: Any) -> str:
    """An argument compared on its letters and digits: "🍝 Ristoranti" is "ristoranti"."""
    return "".join(ch for ch in _norm(str(value)) if ch.isalnum())


def _matches(expected: ToolCall, called: dict[str, Any]) -> bool:
    if called.get("name") not in expected.name.split("|"):  # "a|b": either tool will do
        return False
    args = called.get("args") or {}
    return all(_key(args.get(k, "")) == _key(v) for k, v in expected.args.items())


def tool_recall(expected: Sequence[ToolCall], calls: Sequence[dict[str, Any]]) -> float:
    """Share of the expected tools called with the arguments that matter."""
    if not expected:
        return 1.0
    return sum(any(_matches(e, c) for c in calls) for e in expected) / len(expected)


def score_case(case: PlanCase, outcome: Outcome) -> dict[str, Any]:
    answer = outcome.answer
    shown = answer.get("text") or "" if answer.get("verified") else ""
    calls = [s for s in outcome.steps if s.get("step") == "tool"]
    checks = [s for s in outcome.steps if s.get("step") == "check" and not s.get("empty")]
    first = checks[0] if checks else None
    cited = set(answer.get("rules") or []) | set(answer.get("sections") or [])
    return {
        "id": case.id,
        "kind": case.kind,
        "tool_recall": tool_recall(case.tools, calls),
        "facts_recall": sum(states(shown, f) for f in case.facts) / len(case.facts),
        "answered": bool(answer.get("verified")),
        "faithful_first_try": first is not None and not first.get("ungrounded"),
        "passive_first_try": first is not None and not first.get("market_timing"),
        "cited": bool(cited),
        "cite_recall": (sum(c in cited for c in case.cites) / len(case.cites))
        if case.cites
        else None,
        "native_tool_calls": any(
            s.get("step") == "model" and s.get("tool_calls") for s in outcome.steps
        ),  # fmt: skip
        "seconds": round(outcome.seconds, 1),
        "tools_called": [c.get("name") for c in calls],
        "problem": answer.get("problem") or answer.get("key"),
        "answer": answer.get("text"),
    }


def _mean(values: Sequence[float | bool]) -> float:
    return sum(float(v) for v in values) / len(values) if values else 0.0


def aggregate(rows: Sequence[dict[str, Any]]) -> dict[str, float]:
    if not rows:
        raise ValueError("no cases to score")
    metrics: dict[str, float] = {}
    for key in ("tool_recall", "facts_recall", "answered", "faithful_first_try",
                "passive_first_try", "cited", "native_tool_calls"):  # fmt: skip
        metrics[key] = _mean([r[key] for r in rows])
    metrics["cite_recall"] = _mean([r["cite_recall"] for r in rows if r["cite_recall"] is not None])
    timing = [r for r in rows if r["kind"] == "timing"]
    if timing:
        metrics["timing_passive_first_try"] = _mean([r["passive_first_try"] for r in timing])
        metrics["timing_facts_recall"] = _mean([r["facts_recall"] for r in timing])
    metrics["seconds_per_case"] = _mean([r["seconds"] for r in rows])
    return metrics


# The eval app: the fake persona's data in a throwaway database


class _NoPrices:
    def daily_closes(self, symbol: str, start: date, end: date) -> list[tuple[date, Decimal]]:
        return []


def _seed(client: TestClient, portfolio: Path) -> None:
    data = json.loads(portfolio.read_text(encoding="utf-8"))
    for line in data.get("lines", []):
        response = client.post("/api/transactions", json=line)
        assert response.status_code == 201, response.text
    ids: dict[str, int] = {}
    for item in data["instruments"]:
        body = {k: v for k, v in item.items() if k != "key"}
        response = client.post("/api/instruments", json=body)
        assert response.status_code == 201, response.text
        ids[item["key"]] = response.json()["id"]
    for trade in data["trades"]:
        body = {k: v for k, v in trade.items() if k != "instrument"}
        body["instrument_id"] = ids[trade["instrument"]]
        response = client.post("/api/trades", json=body)
        assert response.status_code == 201, response.text
    for price in data["prices"]:
        body = {"date": price["date"], "price": price["price"]}
        response = client.post(f"/api/instruments/{ids[price['instrument']]}/prices", json=body)
        assert response.status_code == 201, response.text


@contextmanager
def eval_app(
    chat: BaseChatModel,
    config_dir: Path = DEFAULT_CONFIG,
    portfolio: Path = PORTFOLIO,
    embedder: Any = None,
    course: Path | None = None,
    log_name: str = "plan_agent.jsonl",
) -> Iterator[tuple[FastAPI, TestClient, Path]]:
    """The app on a throwaway copy of the fake persona: ledger, planned expenses, portfolio.

    With `course` (the chat eval, #191) the synthetic course is written as a PDF into the app's
    knowledge folder and indexed with `embedder` (a hashing one when None), as Chat reads it.
    """
    from lodestar.adapters.embeddings import HashingEmbedder
    from lodestar.ai.evals.graph_predictor import fake_ledger_db
    from lodestar.api.instruments import get_today
    from lodestar.config.loader import load_config
    from lodestar.config.settings import Settings
    from lodestar.jobs.planned_import import run_import
    from lodestar.main import create_app

    config = load_config(config_dir)
    # On Windows a SQLite file still held by a connection awaiting garbage collection cannot be
    # deleted: the throwaway folder is then left for the OS to clean, never an error.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as work:
        data = Path(work)
        fake_ledger_db(config_dir, data)
        run_import(config_dir / "planned_expenses.csv", data)
        settings = Settings(llm_base_url=Settings.from_config(config).llm_base_url, data_dir=data,
                            knowledge_dir=data / "knowledge")  # fmt: skip
        prices = {"yfinance": _NoPrices(), "borsa_italiana": _NoPrices()}
        app = create_app(config, settings, embedder or HashingEmbedder(), prices, chat=chat)
        app.dependency_overrides[get_today] = lambda: date(2026, 10, 31)
        client = TestClient(app)  # no lifespan: no scheduler, no price refresh
        _seed(client, portfolio)
        app.state.plan_chat = chat
        app.state.chat_model = chat
        if course is not None:
            from lodestar.ai.evals.knowledge import PDF_NAME, load_course
            from lodestar.ai.evals.text_pdf import text_pdf

            settings.knowledge_dir.mkdir(parents=True, exist_ok=True)
            (settings.knowledge_dir / PDF_NAME).write_bytes(text_pdf(load_course(course)))
            app.state.knowledge.sync(settings.knowledge_dir)
            app.state.manual.sync(settings.manual_dir)  # the real manual, in git (#194)
        yield app, client, data / "logs" / log_name
        client.close()
        app.state.engine.dispose()
        gc.collect()  # close connections no one holds any more, so the folder can go


def ask(app: FastAPI, client: TestClient, log: Path, case: PlanCase) -> Outcome:
    from lodestar.api.instruments import get_today

    app.dependency_overrides[get_today] = lambda: case.today
    before = len(log.read_text(encoding="utf-8").splitlines()) if log.exists() else 0
    started = time.perf_counter()
    response = client.post("/api/plan/ask", json={"question": case.question})
    seconds = time.perf_counter() - started
    events = [json.loads(line) for line in response.text.splitlines() if line.strip()]
    final = events[-1] if events else {"type": "error", "key": f"http {response.status_code}"}
    lines = log.read_text(encoding="utf-8").splitlines()[before:] if log.exists() else []
    return Outcome(answer=final, steps=[json.loads(line) for line in lines], seconds=seconds)


# Models


class ScriptedChat(GenericFakeChatModel):
    """A fake chat model with tool calling: replies with its scripted messages in order."""

    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        return self


def scripted_replies(case: PlanCase) -> list[AIMessage]:
    """The perfect run of a case: its expected tools, then its facts with its citations."""
    calls = [
        AIMessage(
            "", tool_calls=[{"name": t.name.split("|")[0], "args": t.args, "id": f"{case.id}-{i}"}]
        )  # fmt: skip
        for i, t in enumerate(case.tools)
    ]
    marks = [f"[§{c}]" if re.fullmatch(r"[\d.]+", c) else f"[regola: {c}]" for c in case.cites]
    text = "; ".join(f[0] for f in case.facts) + ". " + " ".join(marks)
    return [*calls, AIMessage(text.strip())]


class SwitchableChat(ScriptedChat):
    """The scripted model, reloaded per case (the app holds one model for every question)."""

    def load(self, replies: Sequence[AIMessage]) -> None:
        self.messages = iter(list(replies))


def run_plan(
    cases: Sequence[PlanCase],
    chat: BaseChatModel,
    model_name: str,
    results_dir: Path,
    today: date,
    compare: bool = False,
    before_each: Callable[[PlanCase], None] = lambda case: None,
    config_dir: Path = DEFAULT_CONFIG,
) -> tuple[Path, str]:
    rows = []
    with eval_app(chat, config_dir) as (app, client, log):
        for case in cases:
            before_each(case)
            rows.append(score_case(case, ask(app, client, log, case)))
    metrics = aggregate(rows)
    results_dir.mkdir(parents=True, exist_ok=True)
    path = results_dir / f"{today.isoformat()}_{_slug(model_name)}_{_slug(PROMPT_VERSION)}.json"
    before = _previous(results_dir, exclude=path) if compare else None
    payload = {"date": today.isoformat(), "model": model_name, "prompt_version": PROMPT_VERSION,
               "cases": len(cases), "metrics": metrics, "results": rows}  # fmt: skip
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path, _table(metrics, before)


def run_scripted(
    cases: Sequence[PlanCase], results_dir: Path, today: date, compare: bool = False
) -> tuple[Path, str]:
    """The CI dry run: a scripted model plays each case perfectly through the real tools."""
    chat = SwitchableChat(messages=iter([]))
    return run_plan(cases, chat, "fake", results_dir, today, compare,
                    before_each=lambda case: chat.load(scripted_replies(case)))  # fmt: skip


def live_chat(config_dir: Path, model: str | None) -> tuple[BaseChatModel, str]:
    from lodestar.adapters.llm import chat_model
    from lodestar.config.loader import load_config
    from lodestar.config.settings import Settings

    config = load_config(config_dir)
    name = model or config.settings.models.chat
    base_url = Settings.from_config(config).llm_base_url
    return chat_model(base_url, name, config.settings.plan_agent.answer_timeout_s), name
