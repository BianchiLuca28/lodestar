"""The digest explanation eval (#264): the plan agent explains the monthly digest of the fake
persona on several days, as the digest job asks it to.

Each case is a day. The digest is built there by the job's own code, and the agent explains it
with the job's question. Scores: answered; overdue dates written as overdue (a deadline that has
passed never introduced as one still to meet); no moralising filler the plan doesn't say; at
most three sentences; no invented figure on the first try.
"""

import json
import re
import time
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from pydantic import BaseModel

from lodestar.ai.evals.runner import REPO_ROOT, _previous, _slug, _table

DATASET_DIR = REPO_ROOT / "evals" / "datasets" / "digest"
DEFAULT_DATASET = DATASET_DIR / "cases.jsonl"
DEFAULT_RESULTS = REPO_ROOT / "evals" / "results" / "digest"
DEFAULT_CONFIG = REPO_ROOT / "config.example"

MONTHS = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto",
          "settembre", "ottobre", "novembre", "dicembre")  # fmt: skip
# Words that put a date in the past: "era dovuto il 03/11", "andava fatto entro il 03/11".
PAST = re.compile(
    r"\b(era|erano|andava|andavano|doveva|dovevano|dovevi|scadut\w*|in ritardo|non ancora|"
    r"non (è|sono) stat\w*|non risult\w*|mancat\w*|già passat\w*|superat\w*|passat\w*)\b",
    re.I,
)
FILLER = re.compile(
    r"\b(è urgente|urgentemente|disciplina|è fondamentale|è essenziale|è cruciale|"
    r"è importante ricordare|ricorda sempre|ti consiglio vivamente|non trascurare|"
    r"responsabil\w*|abitudin\w*|sforz\w*|impegn\w*|serietà)\b",
    re.I,
)


class DigestCase(BaseModel):
    id: str
    today: date
    note: str = ""


def load_cases(path: Path) -> list[DigestCase]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [DigestCase.model_validate_json(line) for line in lines if line.strip()]


def mentions(answer: str, day: date) -> list[str]:
    """The clauses of the answer that mention a day: 03/11, 3/11, 03/11/2026, 3 novembre."""
    pattern = re.compile(
        rf"(?<!\d)0?{day.day}/{day.month:02d}(?:/\d{{2,4}})?(?!\d)|(?<!\d)0?{day.day}/{day.month}(?!\d)"
        rf"|\b0?{day.day}\s+{MONTHS[day.month - 1]}\b",
        re.I,
    )
    return [c for c in re.split(r"[.;\n]", answer) if pattern.search(c)]


def dates_right(answer: str, overdue: Sequence[date]) -> bool:
    """Every mention of an overdue day says it has passed."""
    return all(PAST.search(c) for d in overdue for c in mentions(answer, d))


def sentences(answer: str) -> int:
    parts = re.split(r"(?<=[.!?])\s+|\n+", answer.strip())
    return sum(1 for p in parts if re.search(r"\w", p))


def score_case(case: DigestCase, overdue: Sequence[date], answer: Any,
               steps: Sequence[dict[str, Any]], seconds: float) -> dict[str, Any]:  # fmt: skip
    text = answer.text if answer.verified else ""
    checks = [s for s in steps if s.get("step") == "check" and "ungrounded" in s]
    return {
        "id": case.id,
        "today": case.today.isoformat(),
        "overdue": [d.isoformat() for d in overdue],
        "answered": bool(text),
        "dates_right": bool(text) and dates_right(text, overdue),
        "no_filler": bool(text) and not FILLER.search(text),
        "short": bool(text) and sentences(text) <= 3,
        "faithful_first_try": bool(checks) and not checks[0]["ungrounded"],
        "problem": answer.problem,
        "seconds": round(seconds, 2),
        "answer": text,
    }


def aggregate(rows: Sequence[dict[str, Any]]) -> dict[str, float]:
    keys = ("answered", "dates_right", "no_filler", "short", "faithful_first_try")
    metrics = {k: sum(bool(r[k]) for r in rows) / len(rows) for k in keys}
    metrics["seconds_per_case"] = sum(r["seconds"] for r in rows) / len(rows)
    return metrics


def run_digest(cases: Sequence[DigestCase], chat: BaseChatModel, model_name: str,
               results_dir: Path, today: date, compare: bool = False,
               config_dir: Path = DEFAULT_CONFIG) -> tuple[Path, str]:  # fmt: skip
    from lodestar.adapters.db.instruments_repo import InstrumentRepository
    from lodestar.adapters.db.planned_expenses_repo import PlannedExpenseRepository
    from lodestar.adapters.db.prices_repo import PriceRepository
    from lodestar.adapters.db.trades_repo import TradeRepository
    from lodestar.adapters.db.transactions_repo import TransactionRepository
    from lodestar.ai.evals.plan import eval_app
    from lodestar.ai.graphs.plan_agent import PROMPT_VERSION, AgentLimits, PlanAgent
    from lodestar.api.ask import ApiSources, ordered_sections
    from lodestar.jobs.digest import QUESTION, build_from_db, digest_text

    rows = []
    with eval_app(chat, config_dir) as (app, _client, _log):
        config, engine = app.state.config, app.state.engine
        settings = config.settings.plan_agent
        limits = AgentLimits(settings.max_tool_calls, settings.tool_timeout_s,
                             settings.answer_timeout_s)  # fmt: skip
        for case in cases:
            digest = build_from_db(config, engine, case.today)
            overdue = [i.date for i in digest.due if i.overdue and i.date is not None]
            steps: list[dict[str, Any]] = []
            agent = PlanAgent(chat, limits, "", steps.append)
            sources = ApiSources(config, TransactionRepository(engine), TradeRepository(engine),
                                 InstrumentRepository(engine), PriceRepository(engine),
                                 PlannedExpenseRepository(engine), case.today)  # fmt: skip
            started = time.perf_counter()
            answer = agent.ask(QUESTION, sources, case.today, ordered_sections(config.plan),
                               facts=digest_text(digest))  # fmt: skip
            rows.append(score_case(case, overdue, answer, steps, time.perf_counter() - started))
    metrics = aggregate(rows)
    results_dir.mkdir(parents=True, exist_ok=True)
    path = results_dir / f"{today.isoformat()}_{_slug(model_name)}_{_slug(PROMPT_VERSION)}.json"
    before = _previous(results_dir, exclude=path) if compare else None
    payload = {"date": today.isoformat(), "model": model_name, "prompt_version": PROMPT_VERSION,
               "cases": len(cases), "metrics": metrics, "results": rows}  # fmt: skip
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path, _table(metrics, before)


SCRIPTED = "Comincia da ciò che è segnato fuori regola, poi segui le scadenze del mese."


def run_scripted(cases: Sequence[DigestCase], results_dir: Path, today: date,
                 compare: bool = False) -> tuple[Path, str]:  # fmt: skip
    """The CI dry run: a scripted model gives a short explanation with no figure and no date."""
    from lodestar.ai.evals.plan import ScriptedChat

    chat = ScriptedChat(messages=iter([AIMessage(SCRIPTED) for _ in cases]))
    return run_digest(cases, chat, "fake", results_dir, today, compare)


def run_live(cases: Sequence[DigestCase], results_dir: Path, today: date, model: str | None,
             compare: bool, config_dir: Path) -> tuple[Path, str]:  # fmt: skip
    from lodestar.ai.evals.plan import live_chat

    chat, name = live_chat(config_dir, model)
    return run_digest(cases, chat, name, results_dir, today, compare, config_dir)
