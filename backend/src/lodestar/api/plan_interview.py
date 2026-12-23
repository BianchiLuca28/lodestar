"""The plan interview on Piano (issue #196, ADR 0033): one question at a time, resumable.

GET shows where the interview is; "start" opens it or resumes it; "answer" sends the user's words
(the only route that calls the model); "accept" takes the suggestion and "skip" leaves an optional
question out, without the model; "back" reopens the last answer; DELETE starts over. The last
answer submits a plan proposal, shown by Piano's "Proposta di piano" card until "Applica".
"""

import datetime as dt
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from lodestar.adapters.db.instruments_repo import InstrumentRepository
from lodestar.adapters.db.plan_proposals_repo import PlanProposalRepository
from lodestar.adapters.db.prices_repo import PriceRepository
from lodestar.adapters.db.trades_repo import TradeRepository
from lodestar.adapters.db.transactions_repo import Filters, TransactionRepository, to_line
from lodestar.ai.graphs.plan_interview import Action, InterviewState, Moved, PlanInterview, Turn
from lodestar.api.buckets import bucket_worth
from lodestar.api.instruments import Today
from lodestar.api.overview import uncounted_categories
from lodestar.config.first_start import is_example
from lodestar.config.interview import BY_ID, Figures, KnownBond, progress
from lodestar.config.models import AppConfig
from lodestar.config.proposal import PlanProposal
from lodestar.domain.buckets import average_monthly_income, average_monthly_spending
from lodestar.domain.errors import Conflict, Unavailable
from lodestar.domain.instruments import BOND

router = APIRouter(prefix="/api/plan/interview", tags=["plan"])

AVERAGE_MONTHS = 12  # the ledger's months the suggestions average over

ValueKind = Literal["text", "amount", "int", "percent", "future_date", "date", "option",
                    "account", "category", "isin", "items"]  # fmt: skip
# The kinds of the numbers a suggestion's reason or a retry names, for the page to format them.
PARAM_KINDS: dict[str, ValueKind] = {
    "amount": "amount", "target": "amount", "today": "amount", "income": "amount",
    "spending": "amount", "house": "amount", "months": "int", "day": "int", "low": "int",
    "high": "int", "date": "date", "words": "text", "slot": "text",
}  # fmt: skip


class InterviewValueOut(BaseModel):
    name: str
    kind: ValueKind
    value: Any  # amounts and rates as strings, dates ISO, lists for several values


class InterviewSlotOut(BaseModel):
    name: str
    kind: ValueKind
    many: bool
    required: bool
    options: list[str]


class InterviewRetryOut(BaseModel):
    reason: str  # piano.interview.retry.<reason>
    params: list[InterviewValueOut]


class InterviewQuestionOut(BaseModel):
    id: str  # piano.interview.q.<id>.text
    section: str
    optional: bool
    items: bool
    slots: list[InterviewSlotOut]
    suggestion: list[InterviewValueOut] | None
    why: str | None  # piano.interview.q.<id>.why.<why>
    why_params: list[InterviewValueOut]
    retry: InterviewRetryOut | None


class InterviewTurnOut(BaseModel):
    question: str
    answer: str | None  # the user's words; null for a button
    outcome: Literal["answered", "accepted", "skipped", "retry", "back"]
    reason: str | None = None
    value: list[InterviewValueOut] | None = None


class InterviewOut(BaseModel):
    status: Literal["none", "asking", "done"]
    question: InterviewQuestionOut | None
    answered: int
    total: int
    transcript: list[InterviewTurnOut]
    proposal_id: int | None
    example_plan: bool  # config/ is still the example copied at the first start


class StepIn(BaseModel):
    """A step on the question the page shows (#257): refused if another one is current now."""

    question_id: str | None


class AnswerIn(StepIn):
    text: str = Field(min_length=1, max_length=2000)


def get_interview(request: Request) -> PlanInterview:
    interview: PlanInterview = request.app.state.plan_interview
    return interview


Interview = Annotated[PlanInterview, Depends(get_interview)]


def _values(qid: str, values: dict[str, Any]) -> list[InterviewValueOut]:
    q = BY_ID[qid]
    if q.items:
        return [InterviewValueOut(name="items", kind="items", value=values.get("items", []))]
    kinds = {s.name: s.kind for s in q.slots}
    return [InterviewValueOut(name=name, kind=kinds[name], value=value)
            for name, value in values.items() if name in kinds]  # fmt: skip


def _params(params: dict[str, Any]) -> list[InterviewValueOut]:
    return [
        InterviewValueOut(name=k, kind=PARAM_KINDS.get(k, "text"), value=v)
        for k, v in params.items()
    ]


def _question(current: dict[str, Any]) -> InterviewQuestionOut:
    q = BY_ID[current["id"]]
    suggestion = current.get("suggestion")
    retry = current.get("retry")
    slots = [InterviewSlotOut(name=s.name, kind=s.kind, many=s.many, required=s.required,
                              options=list(s.options)) for s in q.slots]  # fmt: skip
    again = (
        InterviewRetryOut(reason=retry["reason"], params=_params(retry["params"]))
        if retry
        else None
    )
    return InterviewQuestionOut(
        id=q.id, section=q.section, optional=q.optional, items=q.items, slots=slots,
        suggestion=_values(q.id, suggestion["values"]) if suggestion else None,
        why=suggestion["why"] if suggestion else None,
        why_params=_params(suggestion["params"]) if suggestion else [],
        retry=again,
    )  # fmt: skip


def _turn_out(t: dict[str, Any]) -> InterviewTurnOut:
    value = _values(t["question"], t["value"]) if t.get("value") else None
    return InterviewTurnOut(question=t["question"], answer=t.get("answer"), outcome=t["outcome"],
                            reason=t.get("reason"), value=value)  # fmt: skip


def _out(state: InterviewState, request: Request) -> InterviewOut:
    answers = state.get("answers", {})
    answered, total = progress(answers)
    current = state.get("current")
    status = state.get("status")
    return InterviewOut(
        status="done" if status == "done" else "asking" if current else "none",
        question=_question(current) if current else None,
        answered=answered, total=total,
        transcript=[_turn_out(t) for t in state.get("transcript", [])],
        proposal_id=state.get("proposal_id"),
        example_plan=is_example(Path(request.app.state.config_dir)),
    )  # fmt: skip


def figures(request: Request, today: dt.date) -> Figures:
    """What the config and the ledger say today, for the suggestions."""
    config: AppConfig = request.app.state.config
    engine = request.app.state.engine
    ledger = TransactionRepository(engine)
    lines = [to_line(r) for r in ledger.all_matching(Filters(date_to=today))]
    uncounted = uncounted_categories(config)
    names = [c.name for c in config.categories]
    by_category: dict[str, Decimal] = {}
    for name in names:
        others = uncounted | {n for n in names if n != name}
        spent = average_monthly_spending(lines, today, AVERAGE_MONTHS, others)
        if spent:
            by_category[name] = spent
    instruments = InstrumentRepository(engine)
    worth = bucket_worth(config, ledger, TradeRepository(engine), instruments,
                         PriceRepository(engine), today)  # fmt: skip
    bonds = tuple(
        KnownBond(spec.name, spec.isin, spec.maturity)
        for spec in (i.spec for i in instruments.all())
        if spec.asset_class == BOND and spec.maturity and spec.maturity > today
    )
    return Figures(
        today=today,
        accounts=tuple((a.name, a.type, a.bucket, a.is_default) for a in config.accounts),
        categories=tuple(names),
        discretionary=tuple(c.name for c in config.categories if c.discretionary),
        disclaimer=config.settings.plan_agent.disclaimer,
        income=average_monthly_income(lines, today, AVERAGE_MONTHS, uncounted),
        spending=average_monthly_spending(lines, today, AVERAGE_MONTHS, uncounted),
        category_spending=by_category,
        p3_value=worth.value("P3") if lines or bonds else None,
        p3_cash=worth.cash.get("P3", Decimal(0)) if lines else None,
        bonds=bonds,
    )  # fmt: skip


def _turn(request: Request, today: dt.date, with_model: bool) -> Turn:
    proposals = PlanProposalRepository(request.app.state.engine)

    def submit(proposal: PlanProposal) -> int:
        return proposals.submit(proposal, dt.datetime.now(dt.UTC)).id

    model = request.app.state.chat_model if with_model else None
    return Turn(figures(request, today), submit, model)


def _reply(interview: PlanInterview, action: Action, text: str | None, request: Request,
           today: dt.date, question_id: object = ...) -> InterviewOut:  # fmt: skip
    try:
        turn = _turn(request, today, action == "answer")
        state = interview.reply(action, text, turn, question_id)
    except Moved as exc:
        raise Conflict("error.interviewMoved", str(exc)) from exc
    except (ConnectionError, TimeoutError, OSError) as exc:
        raise Unavailable("error.modelUnavailable", f"the model did not answer: {exc}") from exc
    except Exception as exc:
        if type(exc).__module__.startswith(("openai", "httpx", "httpcore")):
            raise Unavailable("error.modelUnavailable", "the model did not answer") from exc
        raise
    return _out(state, request)


@router.get("")
def interview_state(request: Request, interview: Interview) -> InterviewOut:
    """Where the plan interview is: the current question, the answers so far, or done."""
    return _out(interview.state(), request)


@router.post("/start")
def start_interview(request: Request, interview: Interview, today: Today) -> InterviewOut:
    """Open the interview, or resume it where it was left."""
    return _reply(interview, "start", None, request, today)


@router.post("/answer")
def answer_question(
    body: AnswerIn, request: Request, interview: Interview, today: Today
) -> InterviewOut:
    """The user's answer in words: the model reads it, code checks every value against them."""
    return _reply(interview, "answer", body.text, request, today, body.question_id)


@router.post("/accept")
def accept_suggestion(
    body: StepIn, request: Request, interview: Interview, today: Today
) -> InterviewOut:
    """Take the suggestion as it is (no model call)."""
    return _reply(interview, "accept", None, request, today, body.question_id)


@router.post("/skip")
def skip_question(
    body: StepIn, request: Request, interview: Interview, today: Today
) -> InterviewOut:
    """Leave an optional question out (no model call)."""
    return _reply(interview, "skip", None, request, today, body.question_id)


@router.post("/back")
def go_back(body: StepIn, request: Request, interview: Interview, today: Today) -> InterviewOut:
    """Reopen the last answered question."""
    return _reply(interview, "back", None, request, today, body.question_id)


@router.delete("")
def restart_interview(request: Request, interview: Interview) -> InterviewOut:
    """Forget every answer; the interview starts over at "start"."""
    interview.restart()
    return _out(interview.state(), request)
