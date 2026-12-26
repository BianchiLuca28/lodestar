"""POST /api/plan/ask: a question to the plan agent, answered as a stream (design §6.3, #170).

The response is newline-delimited JSON, one event per line:

    {"type": "progress", "tool": "get_rule_status"}      while the agent reads
    {"type": "answer", "text": …, "verified": …, …}       once the answer passed the checks
    {"type": "error", "key": "error.modelUnavailable"}    when the model did not answer

The agent's tools read the same code as the Piano page, through `ApiSources`.
"""

import datetime as dt
import logging
import threading
import uuid
from dataclasses import asdict
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from lodestar.adapters.agent_log import AgentLog
from lodestar.adapters.db.instruments_repo import InstrumentRepository
from lodestar.adapters.db.planned_expenses_repo import PlannedExpenseRepository
from lodestar.adapters.db.prices_repo import PriceRepository
from lodestar.adapters.db.trades_repo import TradeRepository
from lodestar.adapters.db.transactions_repo import (
    NEWEST_FIRST,
    Filters,
    TransactionRepository,
    to_line,
)
from lodestar.ai.agent_tools import LedgerQuery
from lodestar.ai.graphs.plan_agent import AgentLimits, ModelUnavailable, PlanAgent
from lodestar.ai.graphs.react import Cancelled
from lodestar.api.buckets import list_buckets
from lodestar.api.instruments import Prices, Repo, Today, list_instruments
from lodestar.api.overview import get_config, get_ledger, uncounted_categories
from lodestar.api.plan import instrument_policy, next_p3_order
from lodestar.api.planned_expenses import Planned, list_planned
from lodestar.api.positions import Trades, list_positions
from lodestar.api.rules import rules_status
from lodestar.api.streaming import Put, agent_stream
from lodestar.api.transactions import to_out
from lodestar.config.loader import plan_sections
from lodestar.config.models import AppConfig
from lodestar.domain.name_match import best_match, mentions
from lodestar.domain.stats import ledger_totals

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/plan", tags=["plan"])

_ROW_FIELDS = ("id", "date", "amount", "from_account", "to_account", "category", "subcategory",
               "note", "tag", "exclude_from_stats")  # fmt: skip


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=500)


class ApiSources:
    """The agent's read-only view of the data, computed as the Piano page computes it."""

    def __init__(
        self,
        config: AppConfig,
        ledger: TransactionRepository,
        trades: TradeRepository,
        repo: InstrumentRepository,
        prices: PriceRepository,
        planned: PlannedExpenseRepository,
        today: dt.date,
    ) -> None:
        self.config, self.ledger_repo, self.trades = config, ledger, trades
        self.repo, self.prices, self.planned, self.today = repo, prices, planned, today
        self.plan = config.plan

    def rule_status(self) -> Any:
        c, t = self.config, self.today
        status = rules_status(c, self.ledger_repo, self.trades, self.repo, self.prices, t)
        data: dict[str, Any] = status.model_dump(mode="json")
        # The savings rate is a ratio (0.3621); the agent gets it as a percentage computed
        # here, so it never converts it itself (#263). The rule and Piano are unchanged.
        for rule in data["rules"]:
            if rule["kind"] == "savings_rate" and rule.get("figures"):
                rule["percent"] = {k: f"{Decimal(v) * 100:.2f}%" for k, v in
                                   rule["figures"].items() if v is not None}  # fmt: skip
        return data

    def next_p3_order(self) -> Any:
        c, t = self.config, self.today
        return next_p3_order(c, self.ledger_repo, self.trades, self.repo, self.prices, t)

    def ledger(self, query: LedgerQuery) -> Any:
        # The names the model wrote, resolved to the stored ones (#263): "ristorante" is
        # "🍝 Ristoranti", "contanti" is "Contanti", "Lisbon" is "vacanza-lisbona-2026".
        categories = [c.name for c in self.config.categories]
        accounts = [a.name for a in self.config.accounts]
        tags = self.ledger_repo.tags()
        resolved: dict[str, str] = {}

        def resolve(field: str, wanted: str | None, names: list[str]) -> str | None:
            if wanted is None:
                return None
            found = best_match(wanted, names)
            if found is None:
                return wanted  # matches nothing: the note below lists what there is
            if found != wanted:
                resolved[field] = f"{wanted!r} read as {found!r}"
            return found

        category = resolve("category", query.category, categories)
        also = tuple(mentions(query.text, categories)) if query.text and not category else ()
        account = resolve("account", query.account, accounts)
        tag = resolve("tag", query.tag, tags)
        filters = Filters(query.date_from, query.date_to, account, category, tag, query.text, also)
        rows, count = self.ledger_repo.list(filters, query.limit, 0, NEWEST_FIRST)
        lines = [to_line(row) for row in self.ledger_repo.all_matching(filters)]
        # Spending and income as Panoramica counts them (#203): investments and lines excluded
        # from stats are reported apart, so "quanto ho speso" matches the page.
        totals = ledger_totals(lines, uncounted_categories(self.config))
        applied = {"date_from": filters.date_from, "date_to": filters.date_to,
                   "account": filters.account, "category": filters.category,
                   "tag": filters.tag, "text": filters.q}  # fmt: skip
        out: dict[str, Any] = {
            "filters": {k: str(v) for k, v in applied.items() if v is not None},
            "count": count,
            "totals": {k: f"{v:.2f}" for k, v in asdict(totals).items()},
            "totals_note": "Use these totals; never add amounts yourself. expense is what the user "
            "spent and income what came in, as the app counts them; uncounted_expense and "
            "uncounted_income (investments, lines left out of the stats) are neither; transfer is "
            "money moved between the user's accounts. The savings rate, the emergency fund, the "
            "cap, the monthly contributions and every other rule figure are not computed from "
            "these: get_rule_status has them.",
            "rows": [to_out(r).model_dump(mode="json", include=set(_ROW_FIELDS)) for r in rows],
        }
        if resolved:
            out["resolved"] = resolved
        if also:
            out["text_also_matched_categories"] = list(also)
        if count == 0:  # say what exists, so the next call can use the right name
            out["note"] = (
                "No line matched these filters. Filter names must be one of these. "
                f"Categories: {', '.join(categories)}. Accounts: {', '.join(accounts)}. "
                f"Tags: {', '.join(tags) or 'none'}. text searches notes, subcategories and "
                "category names."
            )
        return out

    def portfolio(self) -> Any:
        c, t = self.config, self.today
        buckets = list_buckets(c, self.ledger_repo, self.trades, self.repo, self.prices, t)
        positions = list_positions(self.trades, self.repo, self.prices, t)
        return {"buckets": buckets.model_dump(mode="json"),
                "positions": positions.model_dump(mode="json")}  # fmt: skip

    def planned_expenses(self) -> Any:
        return list_planned(self.planned, self.today)

    def instruments(self, query: str) -> Any:
        words = query.strip().lower()
        found = [
            i.model_dump(mode="json")
            for i in list_instruments(self.repo, self.prices, self.today)
            if not words
            or any(words in str(v).lower() for v in (i.name, i.ticker, i.isin) if v is not None)
        ]
        return {"instruments": found,
                "policy": instrument_policy(self.config).model_dump(mode="json")}  # fmt: skip


def ordered_sections(plan: str) -> list[str]:
    return sorted(plan_sections(plan), key=lambda s: tuple(int(p) for p in s.split(".")))


def _event(**fields: Any) -> bytes:
    return (AskEvent(**fields).model_dump_json(exclude_none=True) + "\n").encode()


class AskEvent(BaseModel):
    """One line of the stream (documented here for the API schema)."""

    type: str  # progress · answer · error
    tool: str | None = None
    text: str | None = None
    verified: bool | None = None
    problem: str | None = None
    rules: list[str] | None = None
    sections: list[str] | None = None
    tools: list[str] | None = None
    limit: str | None = None
    key: str | None = None


@router.post(
    "/ask",
    response_class=StreamingResponse,
    responses={200: {"content": {"application/x-ndjson": {}}, "model": AskEvent}},
)
def ask_plan(
    body: AskIn,
    request: Request,
    config: Annotated[AppConfig, Depends(get_config)],
    ledger: Annotated[TransactionRepository, Depends(get_ledger)],
    trades: Trades,
    repo: Repo,
    prices: Prices,
    planned: Planned,
    today: Today,
) -> StreamingResponse:
    """Ask the plan agent; progress events, then the answer, one JSON object per line."""
    state = request.app.state
    settings = config.settings.plan_agent
    limits = AgentLimits(
        settings.max_tool_calls, settings.tool_timeout_s, settings.answer_timeout_s
    )
    agent_log: AgentLog = state.agent_log
    agent = PlanAgent(state.plan_chat, limits, settings.disclaimer,
                      agent_log.for_question(uuid.uuid4().hex[:12]))  # fmt: skip
    sources = ApiSources(config, ledger, trades, repo, prices, planned, today)
    cancel = threading.Event()  # set when the page stops or goes away (#256)

    def work(put: Put) -> None:
        try:

            def progress(tool: str) -> None:
                put(_event(type="progress", tool=tool))

            sections = ordered_sections(config.plan)
            answer = agent.ask(body.question, sources, today, sections, progress=progress,
                               cancel=cancel)  # fmt: skip
            put(_event(type="answer", text=answer.text, verified=answer.verified,
                       problem=answer.problem, rules=answer.rules,
                       sections=answer.sections, tools=answer.tools,
                       limit=answer.limit))  # fmt: skip
        except Cancelled:
            log.info("plan answer stopped")
        except ModelUnavailable:
            log.warning("the plan agent's model did not answer", exc_info=True)
            put(_event(type="error", key="error.modelUnavailable"))
        except Exception:
            log.exception("the plan agent failed")
            put(_event(type="error", key="error.agentFailed"))

    return agent_stream(work, cancel)
