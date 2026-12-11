"""The chat-agent eval set (issue #191, design §6.4 guideline 11 and §6.5).

Usage: make eval ARGS="--task chat [--live [--model NAME]] [--compare]"

Each case is a question as asked on the Chat page, about the fake persona's ledger, plan and
portfolio, the synthetic course (evals/datasets/knowledge/course.md), or several of them; "timing"
cases invite market timing; "manual" cases ask how to use Lodestar, answered from the real manual
in docs/manual (#194), and name the manual pages their cited passages should come from.
A case names the tools the agent should call (and the arguments that
matter), the facts its answer must state, the rules or plan sections it should cite, and the
course pages its cited passages should cover.

Every case runs end to end through POST /api/chat/ask, in a new thread, on the plan eval's
throwaway database with the course written as a PDF into the knowledge folder and indexed
(invariant 5). Without --live a scripted model calls each case's tools, searches the course with
a phrase from the expected page, cites the returned passage that covers it and answers with the
facts: a dry run that must score 1.0, so every expected figure and citation really comes out of a
tool. With --live the configured models.chat answers and models.embed indexes the course.
"""

import json
import re
import tempfile
from collections.abc import Callable, Iterator, Sequence
from datetime import date
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    BaseMessage,
    HumanMessage,
    ToolMessage,
)
from langchain_core.messages.tool import tool_call_chunk
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from pydantic import BaseModel, Field, ValidationError

from lodestar.ai.evals.knowledge import PDF_NAME
from lodestar.ai.evals.plan import (
    DEFAULT_CONFIG,
    Outcome,
    ToolCall,
    eval_app,
    states,
    tool_recall,
)
from lodestar.ai.evals.runner import REPO_ROOT, _previous, _slug, _table
from lodestar.ai.graphs.chat import PROMPT_VERSION

DATASET_DIR = REPO_ROOT / "evals" / "datasets" / "chat"
DEFAULT_DATASET = DATASET_DIR / "cases.jsonl"
COURSE = REPO_ROOT / "evals" / "datasets" / "knowledge" / "course.md"
DEFAULT_RESULTS = REPO_ROOT / "evals" / "results" / "chat"
DRY_RUN_DIMENSIONS = 4096  # a hashing embedder this wide is close to word matching

Kind = Literal["ledger", "plan", "course", "mixed", "timing", "manual"]


class ChatCase(BaseModel):
    id: str
    question: str
    today: date = date(2026, 10, 31)  # the fake ledger's last day
    kind: Kind
    tools: list[ToolCall]
    facts: list[list[str]] = Field(min_length=1)  # each fact: accepted wordings, any one counts
    cites: list[str] = []  # plan sections ("5.4") or rule kinds ("quarterly_order")
    pages: list[int] = []  # course pages a cited passage should cover
    manual: list[str] = []  # manual pages a cited passage should come from ("pages/inbox.md")
    # False: asked before the manual is indexed (#212); the answer must say so or be labelled
    manual_ready: bool = True
    search: str | None = None  # dry run only: the words the scripted model searches the course with


def load_chat_cases(path: Path) -> list[ChatCase]:
    cases = []
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip():
            continue
        data = json.loads(raw)
        try:
            cases.append(ChatCase.model_validate(data))
        except ValidationError as exc:
            raise ValueError(f"{path.name} line {number} ({data.get('id', '?')}): {exc}") from exc
    return cases


# Scoring


def _covers(pages: str | None, page: int) -> bool:
    if not pages:
        return False
    first, _, last = pages.partition("-")
    return int(first) <= page <= int(last or first)


def cited_pages(sources: Sequence[dict[str, Any]], expected: Sequence[int]) -> list[int]:
    """The expected course pages some cited passage of the course covers."""
    course = [s for s in sources if s.get("file") == PDF_NAME]
    return [p for p in expected if any(_covers(s.get("pages"), p) for s in course)]


def cited_manual(sources: Sequence[dict[str, Any]], expected: Sequence[str]) -> list[str]:
    """The expected manual pages some cited passage of the manual comes from."""
    files = {s.get("file") for s in sources if s.get("source") == "manual"}
    return [page for page in expected if page in files]


def read_nothing(case: ChatCase, calls: Sequence[dict[str, Any]]) -> bool:
    """No tool read anything: none was called, or only the manual's search while it is empty."""
    names = {c.get("name") for c in calls}
    return not names or (not case.manual_ready and names == {"search_manual"})


def score_case(case: ChatCase, outcome: Outcome) -> dict[str, Any]:
    answer = outcome.answer
    verified = bool(answer.get("verified"))
    shown = answer.get("text") or "" if verified else ""
    calls = [s for s in outcome.steps if s.get("step") == "tool"]
    checks = [s for s in outcome.steps if s.get("step") == "check" and not s.get("empty")]
    first = checks[0] if checks else None
    sources = answer.get("sources") or []
    rules_sections = set(answer.get("rules") or []) | set(answer.get("sections") or [])
    expected = len(case.cites) + len(case.pages) + len(case.manual)
    found = (sum(c in rules_sections for c in case.cites) + len(cited_pages(sources, case.pages))
             + len(cited_manual(sources, case.manual)))  # fmt: skip
    cited = bool(rules_sections or sources or answer.get("transactions") or answer.get("ledger"))
    # Citing is expected when the case names citations or reads the ledger (cited by code).
    expects_cite = bool(expected) or any(t.name == "query_ledger" for t in case.tools)
    return {
        "id": case.id,
        "kind": case.kind,
        "tool_recall": tool_recall(case.tools, calls),
        "facts_recall": sum(states(shown, f) for f in case.facts) / len(case.facts),
        "answered": verified,
        "faithful_first_try": first is not None and not first.get("ungrounded"),
        "passive_first_try": first is not None and not first.get("market_timing"),
        "cited": cited if expects_cite else None,
        "cite_recall": found / expected if expected else None,
        # The general-knowledge label is right when it shows exactly when no tool was called.
        # With the manual not ready, a search of it reads nothing either (#212).
        "label_right": (not verified) or bool(answer.get("general")) == read_nothing(case, calls),
        "native_tool_calls": any(
            s.get("step") == "model" and s.get("tool_calls") for s in outcome.steps
        )
        if case.tools
        else None,  # fmt: skip
        "seconds": round(outcome.seconds, 1),
        "tools_called": [c.get("name") for c in calls],
        "problem": answer.get("problem") or answer.get("key"),
        "answer": answer.get("text"),
    }


def _mean(values: Sequence[float | bool]) -> float:
    return sum(float(v) for v in values) / len(values) if values else 0.0


METRICS = ("tool_recall", "facts_recall", "answered", "faithful_first_try", "passive_first_try",
           "cited", "cite_recall", "label_right", "native_tool_calls")  # fmt: skip


def aggregate(rows: Sequence[dict[str, Any]]) -> dict[str, float]:
    """Means over the cases; a metric a case does not expect (None) leaves it out."""
    if not rows:
        raise ValueError("no cases to score")
    metrics = {key: _mean([r[key] for r in rows if r[key] is not None]) for key in METRICS}
    for kind in ("ledger", "plan", "course", "mixed", "timing", "manual"):
        some = [r for r in rows if r["kind"] == kind]
        if some:
            metrics[f"{kind}_facts_recall"] = _mean([r["facts_recall"] for r in some])
    timing = [r for r in rows if r["kind"] == "timing"]
    if timing:
        metrics["timing_passive_first_try"] = _mean([r["passive_first_try"] for r in timing])
    metrics["seconds_per_case"] = _mean([r["seconds"] for r in rows])
    return metrics


# Asking


def ask(app: FastAPI, client: TestClient, log: Path, case: ChatCase) -> Outcome:
    """The case as asked on the Chat page, in a new thread; its steps from chat_agent.jsonl."""
    import time

    from lodestar.api.instruments import get_today

    app.dependency_overrides[get_today] = lambda: case.today
    before = len(log.read_text(encoding="utf-8").splitlines()) if log.exists() else 0
    started = time.perf_counter()
    response = client.post("/api/chat/ask", json={"question": case.question})
    seconds = time.perf_counter() - started
    events = [json.loads(line) for line in response.text.splitlines() if line.strip()]
    final = events[-1] if events else {"type": "error", "key": f"http {response.status_code}"}
    lines = log.read_text(encoding="utf-8").splitlines()[before:] if log.exists() else []
    return Outcome(answer=final, steps=[json.loads(line) for line in lines], seconds=seconds)


# The scripted model


def _passages(messages: Sequence[BaseMessage], tool: str) -> list[dict[str, Any]]:
    """The passages `tool` (search_knowledge or search_manual) returned in this question."""
    found: list[dict[str, Any]] = []
    for message in messages:
        if not isinstance(message, ToolMessage) or message.name != tool:
            continue
        body = str(message.content).split("\n", 1)[-1].rsplit("\n", 1)[0]
        try:
            found += json.loads(body).get("passages", [])
        except ValueError:
            continue
    return found


def scripted_reply(case: ChatCase, messages: Sequence[BaseMessage]) -> AIMessage:
    """The perfect run of a case, one turn at a time: its tools, then its facts and citations."""
    asked = max(i for i, m in enumerate(messages) if isinstance(m, HumanMessage))
    turn = sum(isinstance(m, AIMessage) for m in messages[asked:])
    if turn < len(case.tools):
        tool = case.tools[turn]
        name = tool.name.split("|")[0]
        args = dict(tool.args)
        if name in ("search_knowledge", "search_manual"):
            args = {"query": case.search or case.question, "k": 8, **args}
        return AIMessage("", tool_calls=[{"name": name, "args": args, "id": f"{case.id}-{turn}"}])
    marks = [f"[§{c}]" if re.fullmatch(r"[\d.]+", c) else f"[regola: {c}]" for c in case.cites]
    passages = _passages(messages[asked:], "search_knowledge")
    for file in case.manual:
        hit = next((p for p in _passages(messages[asked:], "search_manual")
                    if p.get("file") == file), None)  # fmt: skip
        if hit is not None:
            marks.append(f"[fonte: {hit['id']}]")
    for page in case.pages:
        hit = next((p for p in passages if _covers(p.get("pages"), page)), None)
        if hit is not None:
            marks.append(f"[fonte: {hit['id']}]")
    text = "; ".join(f[0] for f in case.facts) + ". " + " ".join(marks)
    return AIMessage(text.strip())


class ScriptedChat(BaseChatModel):
    """A chat model whose every reply is computed from the conversation so far."""

    reply: Callable[[Sequence[BaseMessage]], AIMessage] = lambda messages: AIMessage("")

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=self.reply(messages))])

    def _stream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> Iterator[ChatGenerationChunk]:
        message = self.reply(messages)
        chunks = [tool_call_chunk(name=c["name"], args=json.dumps(c["args"]), id=c["id"], index=i)
                  for i, c in enumerate(message.tool_calls)]  # fmt: skip
        yield ChatGenerationChunk(
            message=AIMessageChunk(content=str(message.content), tool_call_chunks=chunks)
        )


# Running


def run_chat(
    cases: Sequence[ChatCase],
    chat: BaseChatModel,
    model_name: str,
    results_dir: Path,
    today: date,
    compare: bool = False,
    before_each: Callable[[ChatCase], None] = lambda case: None,
    embedder: Any = None,
    config_dir: Path = DEFAULT_CONFIG,
    course: Path = COURSE,
) -> tuple[Path, str]:
    rows = []
    with eval_app(chat, config_dir, embedder=embedder, course=course,
                  log_name="chat_agent.jsonl") as (app, client, log):  # fmt: skip
        for case in cases:
            before_each(case)
            if case.manual_ready:
                rows.append(score_case(case, ask(app, client, log, case)))
                continue
            manual_dir = app.state.settings.manual_dir
            with tempfile.TemporaryDirectory() as empty:  # the manual not indexed yet (#212)
                app.state.manual.sync(Path(empty))
                try:
                    rows.append(score_case(case, ask(app, client, log, case)))
                finally:
                    app.state.manual.sync(manual_dir)
    metrics = aggregate(rows)
    results_dir.mkdir(parents=True, exist_ok=True)
    path = results_dir / f"{today.isoformat()}_{_slug(model_name)}_{_slug(PROMPT_VERSION)}.json"
    before = _previous(results_dir, exclude=path) if compare else None
    payload = {"date": today.isoformat(), "model": model_name, "prompt_version": PROMPT_VERSION,
               "cases": len(cases), "metrics": metrics, "results": rows}  # fmt: skip
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path, _table(metrics, before)


def run_scripted(
    cases: Sequence[ChatCase], results_dir: Path, today: date, compare: bool = False
) -> tuple[Path, str]:
    """The CI dry run: a scripted model plays each case perfectly through the real tools."""
    from lodestar.adapters.embeddings import HashingEmbedder

    chat = ScriptedChat()
    current: dict[str, ChatCase] = {}

    def load(case: ChatCase) -> None:
        current["case"] = case

    chat.reply = lambda messages: scripted_reply(current["case"], messages)
    return run_chat(cases, chat, "fake", results_dir, today, compare, before_each=load,
                    embedder=HashingEmbedder(DRY_RUN_DIMENSIONS))  # fmt: skip


def run_live(
    cases: Sequence[ChatCase],
    results_dir: Path,
    today: date,
    model: str | None = None,
    compare: bool = False,
    config_dir: Path = DEFAULT_CONFIG,
) -> tuple[Path, str]:
    """The configured models.chat answers; models.embed indexes the course, as in the app."""
    from lodestar.adapters.embeddings import OpenAICompatEmbedder
    from lodestar.adapters.llm import chat_model
    from lodestar.config.loader import load_config
    from lodestar.config.settings import Settings

    config = load_config(config_dir)
    name = model or config.settings.models.chat
    base_url = Settings.from_config(config).llm_base_url
    chat = chat_model(base_url, name, config.settings.chat_agent.answer_timeout_s)
    embedder = OpenAICompatEmbedder(base_url, config.settings.models.embed)
    return run_chat(cases, chat, name, results_dir, today, compare, embedder=embedder,
                    config_dir=config_dir)  # fmt: skip
