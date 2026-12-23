"""Plan proposals on Piano (issue #195, ADR 0032): submitted, previewed, applied or discarded.

GET shows the pending proposal with the files it would write, each as a diff against the current
one, and the problems that keep it from applying. POST /apply checks the files exactly as at
startup, writes the ones that change (all or none, with a dated backup, #258), switches the
running app to them and adds the planned expenses Piano doesn't have yet. No model is involved.
"""

import datetime as dt
from decimal import Decimal
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from lodestar.adapters.config_store import CONFIG_LOCK
from lodestar.adapters.db.plan_proposals_repo import PlanProposalRepository, StoredProposal
from lodestar.adapters.db.planned_expenses_repo import PlannedExpenseRepository
from lodestar.adapters.db.transactions_repo import Filters, TransactionRepository, to_line
from lodestar.adapters.plan_writer import apply as write_files
from lodestar.adapters.plan_writer import check, preview, render
from lodestar.api.instruments import Today
from lodestar.api.overview import uncounted_categories
from lodestar.config.first_start import clear_example
from lodestar.config.models import AppConfig
from lodestar.config.plan_files import BuiltPlan, build_plan
from lodestar.config.proposal import PlanProposal
from lodestar.domain.buckets import average_monthly_spending
from lodestar.domain.errors import Conflict, NotFound
from lodestar.domain.planned import PlannedSpec

router = APIRouter(prefix="/api/plan/proposal", tags=["plan"])


def get_repo(request: Request) -> PlanProposalRepository:
    return PlanProposalRepository(request.app.state.engine)


Repo = Annotated[PlanProposalRepository, Depends(get_repo)]


class FileOut(BaseModel):
    name: str
    changed: bool
    diff: str  # unified diff of the current file against the new one; empty when unchanged


class PlanProposalOut(BaseModel):
    id: int
    created_at: dt.datetime
    proposal: PlanProposal
    spending: Decimal  # the monthly spending the derived numbers use
    spending_from_ledger: bool  # False: the user's estimate, the ledger has no full month yet
    files: list[FileOut]
    problems: list[str]  # why it can't be applied; empty when it can


class AppliedOut(BaseModel):
    written: list[str]  # the files changed, their previous versions in config/.backups/
    planned_added: list[str]  # planned expenses added to Piano


def _built(stored: StoredProposal, request: Request, today: dt.date) -> BuiltPlan:
    config: AppConfig = request.app.state.config
    ledger = TransactionRepository(request.app.state.engine)
    lines = [to_line(r) for r in ledger.all_matching(Filters(date_to=today))]
    months = stored.proposal.emergency.average_over_months
    spending = average_monthly_spending(lines, today, months, uncounted_categories(config))
    return build_plan(stored.proposal, config, today, spending)


def _out(stored: StoredProposal, request: Request, today: dt.date) -> PlanProposalOut:
    built = _built(stored, request, today)
    config_dir = Path(request.app.state.config_dir)
    texts = render(config_dir, built)
    problems = list(built.problems) or check(config_dir, texts)[1]
    return PlanProposalOut(
        id=stored.id, created_at=stored.created_at, proposal=stored.proposal,
        spending=built.spending, spending_from_ledger=built.spending_from_ledger,
        files=[FileOut(name=f.name, changed=f.changed, diff=f.diff)
               for f in preview(config_dir, texts)],
        problems=problems,
    )  # fmt: skip


@router.get("")
def pending_proposal(request: Request, repo: Repo, today: Today) -> PlanProposalOut | None:
    """The pending plan proposal with its preview, or null when there is none."""
    stored = repo.pending()
    return None if stored is None else _out(stored, request, today)


@router.post("")
def submit_proposal(
    body: PlanProposal, request: Request, repo: Repo, today: Today
) -> PlanProposalOut:
    """Store a plan proposal as the pending one (an earlier pending one is discarded)."""
    stored = repo.submit(body, dt.datetime.now(dt.UTC))
    return _out(stored, request, today)


@router.post("/apply")
def apply_proposal(request: Request, repo: Repo, today: Today) -> AppliedOut:
    """Check, write and use the pending proposal's files; add its new planned expenses. The files
    are written all or none (#258); the proposal is marked applied only after."""
    with CONFIG_LOCK:
        return _apply(request, repo, today)


def _apply(request: Request, repo: PlanProposalRepository, today: dt.date) -> AppliedOut:
    stored = repo.pending()
    if stored is None:
        raise NotFound("no pending plan proposal")
    built = _built(stored, request, today)
    config_dir = Path(request.app.state.config_dir)
    texts = render(config_dir, built)
    loaded, problems = (None, built.problems) if built.problems else check(config_dir, texts)
    if loaded is None:
        raise Conflict("error.planProposalInvalid", "; ".join(problems))
    written = write_files(config_dir, texts)
    request.app.state.config = loaded
    clear_example(config_dir)  # the plan is the user's now (#196)
    planned = PlannedExpenseRepository(request.app.state.engine)
    known = {p.spec.name.casefold() for p in planned.all()}
    added = []
    for item in stored.proposal.planned:
        if item.name.casefold() not in known:
            planned.add(PlannedSpec(item.name, item.amount, item.expected_date, item.expected))
            added.append(item.name)
    repo.decide(stored.id, "applied", dt.datetime.now(dt.UTC))
    return AppliedOut(written=written, planned_added=added)


@router.post("/discard")
def discard_proposal(repo: Repo) -> None:
    """Drop the pending proposal; nothing is written."""
    stored = repo.pending()
    if stored is None:
        raise NotFound("no pending plan proposal")
    repo.decide(stored.id, "discarded", dt.datetime.now(dt.UTC))
