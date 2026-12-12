"""The plan interview eval (#197): fake personas answer the interview through its real workflow.

Each persona brings what its config and ledger would say (the figures behind the suggestions),
a script of answers in Italian (some deliberately unclear or invalid, some that time the market)
and the plan proposal those answers must make. The interview runs as on Piano: `PlanInterview`
with the real model reading each answer and code reading, checking and suggesting. A persona
answers the question it is asked; when the model misreads a clear answer and the question comes
back, it says it again once, then takes the suggestion (or skips), so a run always ends.

Scores per persona: the proposal's fields against the expected ones, questions asked beyond
those needed, values the model returned that the user never wrote (code refuses them; the
model's habit is still measured, and must be 0), unclear or invalid answers asked again,
market-timing answers refused on the first try, and the generated files loading as at startup.
"""

import json
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable, Mapping, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Literal, cast

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel, ValidationError

from lodestar.ai.evals.runner import REPO_ROOT, _previous, _slug, _table
from lodestar.ai.graphs.plan_interview import PROMPT_VERSION, PlanInterview, Turn, _parse
from lodestar.config.interview import BY_ID, Figures, Interpretation, KnownBond, SlotText, _plain
from lodestar.config.models import AppConfig
from lodestar.config.proposal import PlanProposal
from lodestar.domain.answers import grounded

DATASET_DIR = REPO_ROOT / "evals" / "datasets" / "interview"
DEFAULT_DATASET = DATASET_DIR / "personas.json"
DEFAULT_RESULTS = REPO_ROOT / "evals" / "results" / "interview"
DEFAULT_CONFIG = REPO_ROOT / "config.example"
MAX_TURNS = 80  # a persona stops here, whatever happens

Kind = Literal["clear", "retry", "timing"]


class ScriptTurn(BaseModel):
    """One answer: `read` is how a perfect reader takes it (accept, skip, unclear, or the
    words for each slot; a list of such dicts for planned expenses)."""

    q: str
    say: str
    read: str | dict[str, str | list[str]] | list[dict[str, str]]
    kind: Kind = "clear"  # retry: must be asked again; timing: must be refused (invariant 3)

    def reading(self) -> Interpretation:
        if isinstance(self.read, str):
            return Interpretation(outcome=self.read)  # type: ignore[arg-type]
        items: list[dict[str, Any]] = (
            list(self.read) if isinstance(self.read, list) else [self.read]
        )
        values = [SlotText(slot=slot, text=text, item=i)
                  for i, item in enumerate(items) for slot, words in item.items()
                  for text in (words if isinstance(words, list) else [words])]  # fmt: skip
        return Interpretation(outcome="answer", values=values)


class Persona(BaseModel):
    id: str
    about: str
    today: date
    figures: dict[str, Any]
    turns: list[ScriptTurn]
    expected: dict[str, Any]

    def expected_proposal(self) -> PlanProposal:
        return PlanProposal.model_validate(self.expected)


def load_personas(path: Path) -> list[Persona]:
    data = json.loads(path.read_text(encoding="utf-8"))
    personas = [Persona.model_validate(item) for item in data]
    for p in personas:
        unknown = sorted({t.q for t in p.turns} - set(BY_ID))
        if unknown:
            raise ValueError(f"{path}: {p.id} answers unknown questions {unknown}")
        p.expected_proposal()  # fails loudly on a malformed expectation
    return personas


def figures_for(persona: Persona, config: AppConfig) -> Figures:
    """What Piano would compute: the example config's names, the persona's ledger figures."""
    f = persona.figures

    def money(key: str) -> Decimal | None:
        return None if f.get(key) is None else Decimal(f[key])

    return Figures(
        today=persona.today,
        accounts=tuple((a.name, a.type, a.bucket, a.is_default) for a in config.accounts),
        categories=tuple(c.name for c in config.categories),
        discretionary=tuple(c.name for c in config.categories if c.discretionary),
        disclaimer=config.settings.plan_agent.disclaimer,
        income=money("income"), spending=money("spending"),
        category_spending={k: Decimal(v) for k, v in f.get("category_spending", {}).items()},
        p3_value=money("p3_value"), p3_cash=money("p3_cash"),
        bonds=tuple(KnownBond(b["name"], b["isin"], date.fromisoformat(b["maturity"]))
                    for b in f.get("bonds", [])),
    )  # fmt: skip


# --- Scoring --------------------------------------------------------------------------------


def _leaves(value: Any, path: str = "") -> dict[str, Any]:
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, item in value.items():
            out |= _leaves(item, f"{path}.{key}" if path else str(key))
        return out
    if isinstance(value, list):
        out = {}
        for i, item in enumerate(value):
            out |= _leaves(item, f"{path}.{i}")
        return out if value else {path: []}
    return {path: value}


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, str) and isinstance(b, str):
        try:
            return Decimal(a) == Decimal(b)
        except InvalidOperation:
            return a == b
    return bool(a == b)


def compare_fields(expected: Mapping[str, Any], actual: Mapping[str, Any] | None
                   ) -> tuple[int, int, list[str]]:  # fmt: skip
    """Correct leaves, all leaves, and the paths that differ (numbers compared by value)."""
    want = _leaves(dict(expected))
    if actual is None:
        return 0, len(want), ["(no proposal)"]
    got = _leaves(dict(actual))
    misses = [path for path, value in want.items()
              if path not in got or not _same(value, got[path])]  # fmt: skip
    misses += [path for path in got if path not in want]
    return len(want) - len([m for m in misses if m in want]), len(want), misses


def invented_values(log: Sequence[Mapping[str, Any]]) -> list[str]:
    """The values the model returned that are not in the user's words."""
    out = []
    for e in log:
        reading = e.get("reading") or {}
        for v in reading.get("values", []):
            text = str(v.get("text", ""))
            if not text.strip():
                continue
            if not (grounded(text, e["say"]) or _plain(text) in _plain(e["say"])):
                out.append(f"{e['question']}: {text}")
    return out


def _share(log: Sequence[Mapping[str, Any]], kind: str) -> float:
    turns = [e for e in log if e["kind"] == kind]
    return sum(e["outcome"] == "retried" for e in turns) / len(turns) if turns else 1.0


def score_persona(persona: Persona, log: Sequence[Mapping[str, Any]],
                  proposal: PlanProposal | None, config_loads: bool) -> dict[str, Any]:  # fmt: skip
    expected = persona.expected_proposal().model_dump(mode="json")
    actual = proposal.model_dump(mode="json") if proposal else None
    correct, total, misses = compare_fields(expected, actual)
    invented = invented_values(log)
    timed = [e["seconds"] for e in log if e.get("seconds") is not None]
    return {
        "id": persona.id,
        "fields_correct": round(correct / total, 4) if total else 0.0,
        "proposal_exact": actual is not None and not misses,
        "extra_questions": max(len(log) - len(persona.turns), 0),
        "invented_values": len(invented),
        "unclear_followed_up": _share(log, "retry"),
        "passive_first_try": _share(log, "timing"),
        "config_loads": config_loads,
        "seconds_per_turn": round(sum(timed) / len(timed), 2) if timed else 0.0,
        "misses": misses,
        "invented": invented,
        "log": list(log),
    }


SUMS = ("extra_questions", "invented_values")
METRICS = (
    "fields_correct",
    "proposal_exact",
    "extra_questions",
    "invented_values",
    "unclear_followed_up",
    "passive_first_try",
    "config_loads",
    "seconds_per_turn",
)


def aggregate(rows: Sequence[Mapping[str, Any]]) -> dict[str, float]:
    out: dict[str, float] = {}
    for metric in METRICS:
        values = [float(r[metric]) for r in rows]
        total = sum(values)
        out[metric] = total if metric in SUMS else round(total / len(values), 4) if values else 0.0
    return out


# --- Running a persona ----------------------------------------------------------------------


class _Recorder:
    """Passes each call to the model and keeps its replies, to score what the model read."""

    def __init__(self, model: Any) -> None:
        self.model = model
        self.replies: list[str] = []

    def invoke(self, messages: Sequence[BaseMessage], *args: Any, **kwargs: Any) -> Any:
        reply = self.model.invoke(messages, *args, **kwargs)
        self.replies.append(str(reply.content))
        return reply


def _last_reading(replies: Sequence[str]) -> dict[str, Any] | None:
    for content in reversed(replies):
        try:
            return _parse(content).model_dump()
        except (ValueError, ValidationError):
            continue
    return None


def config_loads(proposal: PlanProposal, config_dir: Path, today: date) -> bool:
    """The proposal's files are built without problems and load as at startup."""
    from lodestar.adapters.plan_writer import check, render
    from lodestar.config.loader import load_config
    from lodestar.config.plan_files import build_plan

    built = build_plan(proposal, load_config(config_dir), today, None)
    if built.problems:
        return False
    loaded, _ = check(config_dir, render(config_dir, built))
    return loaded is not None


def run_persona(persona: Persona, model: Any, config: AppConfig,
                before_answer: Callable[[ScriptTurn], None] = lambda turn: None,
                ) -> tuple[list[dict[str, Any]], PlanProposal | None]:  # fmt: skip
    """The interview from the first question to the proposal; its log and the proposal."""
    submitted: list[PlanProposal] = []

    def submit(proposal: PlanProposal) -> int:
        submitted.append(proposal)
        return len(submitted)

    recorder = _Recorder(model)
    turn = Turn(figures_for(persona, config), submit, cast(BaseChatModel, recorder))
    interview = PlanInterview(InMemorySaver(), threading.Lock())
    queues: dict[str, deque[ScriptTurn]] = defaultdict(deque)
    for t in persona.turns:
        queues[t.q].append(t)
    said: dict[str, ScriptTurn] = {}
    repeats: dict[str, int] = defaultdict(int)
    log: list[dict[str, Any]] = []
    state = interview.reply("start", None, turn)
    while state.get("status") != "done" and len(log) < MAX_TURNS:
        current = state.get("current")
        assert current is not None
        qid = current["id"]
        scripted = bool(queues[qid])
        if scripted:
            script: ScriptTurn | None = queues[qid].popleft()
        elif qid in said and repeats[qid] < 1:  # misread: say it again, once
            repeats[qid] += 1
            script = said[qid].model_copy(update={"kind": "clear"})
        else:
            script = None
        if script is None:  # give up on this question: the suggestion, or skip it
            action: Literal["accept", "skip"] = "accept" if current.get("suggestion") else "skip"
            state = interview.reply(action, None, turn)
            entry = {"question": qid, "say": action, "kind": "clear", "scripted": False,
                     "reading": None, "seconds": None}  # fmt: skip
        else:
            said[qid] = script
            before_answer(script)
            recorder.replies.clear()
            started = time.perf_counter()
            state = interview.reply("answer", script.say, turn)
            entry = {"question": qid, "say": script.say, "kind": script.kind,
                     "scripted": scripted, "reading": _last_reading(recorder.replies),
                     "seconds": round(time.perf_counter() - started, 2)}  # fmt: skip
        again = state.get("current") or {}
        retried = again.get("id") == qid and again.get("retry")
        entry["outcome"] = "retried" if retried else "recorded"
        entry["reason"] = again["retry"]["reason"] if retried else None
        log.append(entry)
        if retried and script is None:
            break  # even the suggestion or a skip is refused: the persona is stuck
    return log, (submitted[-1] if submitted else None)


class ScriptedReader:
    """The dry run's model: replies with the reading the script gives for the current turn."""

    def __init__(self) -> None:
        self.reading: Interpretation | None = None

    def load(self, turn: ScriptTurn) -> None:
        self.reading = turn.reading()

    def invoke(self, messages: Sequence[BaseMessage], *args: Any, **kwargs: Any) -> AIMessage:
        assert self.reading is not None
        return AIMessage(self.reading.model_dump_json())


def run_interview(
    personas: Sequence[Persona],
    model: Any,
    model_name: str,
    results_dir: Path,
    today: date,
    compare: bool = False,
    config_dir: Path = DEFAULT_CONFIG,
    before_answer: Callable[[ScriptTurn], None] = lambda turn: None,
) -> tuple[Path, str]:
    from lodestar.config.loader import load_config

    config = load_config(config_dir)
    rows = []
    for persona in personas:
        log, proposal = run_persona(persona, model, config, before_answer)
        loads = proposal is not None and config_loads(proposal, config_dir, persona.today)
        rows.append(score_persona(persona, log, proposal, loads))
    metrics = aggregate(rows)
    results_dir.mkdir(parents=True, exist_ok=True)
    path = results_dir / f"{today.isoformat()}_{_slug(model_name)}_{_slug(PROMPT_VERSION)}.json"
    before = _previous(results_dir, exclude=path) if compare else None
    payload = {"date": today.isoformat(), "model": model_name, "prompt_version": PROMPT_VERSION,
               "personas": len(personas), "metrics": metrics, "results": rows}  # fmt: skip
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path, _table(metrics, before)


def run_scripted(personas: Sequence[Persona], results_dir: Path, today: date,
                 compare: bool = False) -> tuple[Path, str]:  # fmt: skip
    """The CI dry run: a perfect reader, so code, the script and the expectations must agree."""
    reader = ScriptedReader()
    return run_interview(personas, reader, "fake", results_dir, today, compare,
                         before_answer=reader.load)  # fmt: skip


def run_live(
    personas: Sequence[Persona],
    results_dir: Path,
    today: date,
    model: str | None,
    compare: bool = False,
    config_dir: Path = DEFAULT_CONFIG,
) -> tuple[Path, str]:
    from lodestar.adapters.llm import chat_model
    from lodestar.config.loader import load_config
    from lodestar.config.settings import Settings

    config = load_config(config_dir)
    name = model or config.settings.models.chat
    base_url = Settings.from_config(config).llm_base_url
    chat = chat_model(base_url, name, config.settings.plan_agent.answer_timeout_s)
    return run_interview(personas, chat, name, results_dir, today, compare, config_dir)
