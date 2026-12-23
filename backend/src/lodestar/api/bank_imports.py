"""Upload a bank statement: one draft per movement, to review in the Inbox (issue #134,
design §4 flow 4, ADR 0010, 0024).

The file's bytes are the request body, so no multipart dependency is needed; the account and the
file's name come as query parameters. The file is read in memory and never stored.
"""

import datetime as dt
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request, status
from pydantic import BaseModel

from lodestar.adapters import bank_xlsx
from lodestar.adapters.db.bank_formats_repo import BankFormatRepository
from lodestar.adapters.db.bank_imports_repo import BankImportRepository, StoredImport
from lodestar.adapters.db.drafts_repo import DraftRepository
from lodestar.adapters.db.instruments_repo import InstrumentRepository
from lodestar.adapters.db.trades_repo import TradeRepository
from lodestar.api.balances import Config
from lodestar.api.bank_formats import known_formats
from lodestar.api.transactions import ERRORS, Cat
from lodestar.config.catalog import security_categories_of
from lodestar.config.models import AppConfig
from lodestar.domain.bank_formats import (
    FinalBalance,
    SecurityMovement,
    read_statement,
    reconcile,
)
from lodestar.domain.coupons import Bond
from lodestar.domain.drafts import held_back, possible_duplicates
from lodestar.domain.errors import DomainError, FieldError
from lodestar.domain.instruments import BOND
from lodestar.domain.securities import (
    KnownInstrument,
    RecordedTrade,
    SecurityPlan,
    coupon_lookup,
    plan_securities,
    signed_total,
)
from lodestar.jobs.parse_inbound import safe_sync

router = APIRouter(prefix="/api/bank-imports", tags=["bank-imports"], responses=ERRORS)

MAX_BYTES = 10 * 1024 * 1024  # a year of movements is well under 1 MB


class SkippedOut(BaseModel):
    row: int  # as the spreadsheet numbers it
    # notBooked · zeroAmount · badDate · badAmount · inLedger · inInbox · inTrades · inNet
    reason: str
    ref: int | None = None  # inLedger: the ledger line's id; inInbox: the draft's; inTrades: trade


class FinalBalanceOut(BaseModel):
    """The balance the bank states at the end of the export's period (#138)."""

    date: dt.date
    amount: Decimal  # signed


class BankImportOut(BaseModel):
    id: int
    account: str
    format: str  # the bank's name, e.g. "Intesa Sanpaolo"
    file_name: str
    created_at: dt.datetime
    rows_read: int
    drafts_created: int
    to_check: int  # new drafts near a ledger line, flagged "possibile duplicato"
    skipped: list[SkippedOut]
    final_balance: FinalBalanceOut | None = None  # Fineco states one; offered as a balance check


class PendingImportOut(BaseModel):
    id: int
    account: str
    format: str  # the bank's name, e.g. "Intesa Sanpaolo"
    file_name: str
    created_at: dt.datetime
    pending: int  # drafts still to review


class LeftOut(BaseModel):
    draft_id: int
    reason: str  # tradeProposal · noCategory · possibleDuplicate · an error key from validation


class ApprovedOut(BaseModel):
    approved: list[int]  # draft ids, now in the ledger
    left: list[LeftOut]  # still pending, and why


def get_repo(request: Request) -> BankImportRepository:
    return BankImportRepository(request.app.state.engine)


Repo = Annotated[BankImportRepository, Depends(get_repo)]


def _out(stored: StoredImport, final: FinalBalance | None = None) -> BankImportOut:
    return BankImportOut(
        id=stored.id,
        account=stored.account,
        format=stored.format.label,
        file_name=stored.file_name,
        created_at=stored.created_at,
        rows_read=stored.rows_read,
        drafts_created=stored.drafts_created,
        to_check=stored.to_check,
        skipped=[SkippedOut(row=s.row, reason=s.reason, ref=s.ref) for s in stored.skipped],
        final_balance=FinalBalanceOut(date=final.day, amount=final.amount) if final else None,
    )


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
            },
        }
    },
)
async def import_statement(
    request: Request,
    background: BackgroundTasks,
    config: Config,
    repo: Repo,
    account: Annotated[str, Query(min_length=1)],
    file_name: Annotated[str, Query(min_length=1, max_length=255)],
    format: Annotated[str | None, Query(description="a format's name; none: recognised")] = None,
) -> BankImportOut:
    """Read the statement and create one pending draft per movement, with the report; their
    categories are suggested in the background. The format is recognised from the file's header
    among the built-in and saved ones (#144), or is the one the user chose."""
    if account not in {a.name for a in config.accounts}:
        raise FieldError("error.unknownAccount", "account", f"unknown account {account!r}")
    formats = known_formats(BankFormatRepository(request.app.state.engine))
    chosen = None
    if format is not None:
        chosen = next((f for f in formats if f.name == format), None)
        if chosen is None:
            raise FieldError("error.unknownBankFormat", "format", f"no format {format!r}")
    content = await request.body()
    if not content or len(content) > MAX_BYTES:
        raise FieldError("error.notXlsx", "file", "empty or larger than 10 MB")
    workbook = bank_xlsx.read(content, formats, chosen)
    statement = read_statement(workbook.rows, workbook.format, account)
    found_lines, in_trades = statement.lines, []
    if statement.securities:
        planned = _securities(request, config, statement.securities, account)
        found_lines, in_trades = found_lines + planned.lines, planned.skipped
    if found_lines:  # what is already in the ledger or the Inbox is not drafted again
        days = [line.day for line in found_lines]
        ledger, inbox = repo.known(account, min(days), max(days))
        found = reconcile(sorted(found_lines, key=lambda line: line.row), ledger, inbox, account)
        lines, skipped, to_check = found.new, statement.skipped + found.skipped, found.to_check
    else:
        lines, skipped, to_check = [], statement.skipped, 0
    skipped = sorted(skipped + in_trades, key=lambda s: s.row)
    rows_read = len(statement.lines) + len(statement.skipped) + len(statement.securities)
    stored = repo.record(account, workbook.format, file_name, lines, skipped, to_check, rows_read)
    # The report goes back at once; the model suggests categories afterwards (#137).
    background.add_task(request.app.state.suggester.run)
    return _out(stored, statement.final_balance)


def _securities(
    request: Request, config: AppConfig, movements: list[SecurityMovement], account: str
) -> SecurityPlan:
    """A broker's investment movements (#139): matched to the recorded trades, proposed as
    trades, or drafted as coupons and fees, checked against the bond calendar."""
    engine = request.app.state.engine
    stored = InstrumentRepository(engine).all()
    trades = TradeRepository(engine).log()
    known = [KnownInstrument(i.id, i.spec.name, i.spec.isin, i.spec.maturity) for i in stored]
    recorded = [
        RecordedTrade(t.id, t.spec.date, t.spec.account, signed_total(t.spec, t.asset_class))
        for t in trades
    ]
    bonds = [Bond(i.id, i.spec, i.tax_rate) for i in stored if i.spec.asset_class == BOND]
    expected = coupon_lookup(bonds, [t.spec for t in trades], account)
    return plan_securities(
        movements, account, recorded, known, security_categories_of(config), expected
    )


@router.get("")
def list_imports(request: Request, repo: Repo) -> list[PendingImportOut]:
    """The imports that still have drafts to review, newest first (#136)."""
    formats = known_formats(BankFormatRepository(request.app.state.engine))
    labels = {f.name: f.label for f in formats}
    return [
        PendingImportOut(
            id=i.id,
            account=i.account,
            format=labels.get(i.format, i.format),  # a deleted format: its name
            file_name=i.file_name,
            created_at=i.created_at,
            pending=i.pending,
        )
        for i in repo.with_pending()
    ]


@router.post("/{import_id}/approve")
def approve_import(import_id: int, request: Request, repo: Repo, catalog: Cat) -> ApprovedOut:
    """Approve every pending draft of the import that can go as it is (#136): each through the
    one approval path, in its own transaction, so a failure leaves the others approved."""
    drafts = DraftRepository(request.app.state.engine)
    approved: list[int] = []
    left: list[LeftOut] = []
    for draft_id in repo.pending_drafts(import_id):
        stored = drafts.get(draft_id)
        lines = stored.lines
        duplicates = [possible_duplicates(line, drafts.near(line)) for line in lines]
        reason = held_back(
            lines,
            duplicates,
            proposal=stored.draft.proposal is not None,
            review_note=stored.draft.review_note,
        )
        if reason is not None:
            left.append(LeftOut(draft_id=draft_id, reason=reason))
            continue
        try:
            drafts.approve(draft_id, catalog)
        except DomainError as exc:
            left.append(LeftOut(draft_id=draft_id, reason=exc.key))
            continue
        approved.append(draft_id)
    if approved:
        safe_sync(
            request.app.state.examples, request.app.state.outages["ollama"]
        )  # the parser learns from what was approved
    return ApprovedOut(approved=approved, left=left)
