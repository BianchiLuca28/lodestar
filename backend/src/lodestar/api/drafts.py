"""Drafts API: list, create, edit (new version), approve, reject (design §6.1, §8 Inbox)."""

import datetime as dt
from dataclasses import asdict
from decimal import Decimal
from typing import Annotated, Literal, cast

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel

from lodestar.adapters.db.drafts_repo import (
    CHAT_SOURCES,
    QUEUED,
    DraftRepository,
    StoredDraft,
    load_proposal,
)
from lodestar.adapters.documents import pdf_preview
from lodestar.adapters.receipt_store import ReceiptStore
from lodestar.api.transactions import ERRORS, Cat, TransactionIn
from lodestar.domain.drafts import possible_duplicates
from lodestar.domain.errors import DomainError, NotFound
from lodestar.domain.ledger import Catalog, LineInput, validate_line
from lodestar.domain.review_notes import decode
from lodestar.jobs.parse_inbound import safe_sync

router = APIRouter(prefix="/api/drafts", tags=["drafts"], responses=ERRORS)

DraftStatus = Literal["pending", "approved", "rejected"]
DraftSource = Literal["telegram", "receipt", "bank_xlsx"]
Author = Literal["ai", "user"]


class DraftLine(TransactionIn):
    """A proposed line in responses; its own schema keeps `TransactionIn` input-only."""


class DraftLineOut(DraftLine):
    possible_duplicates: list[int]


class DraftVersionOut(BaseModel):
    version: int
    lines: list[DraftLine]
    author: Author
    created_at: dt.datetime


class ProposalOut(BaseModel):
    """The trade a broker's movement proposes (#139): recorded with the trade form."""

    kind: Literal["trade", "redemption"]
    side: Literal["buy", "sell"]
    instrument_id: int | None  # None: not recognised
    quantity: Decimal | None
    price: Decimal | None  # a redemption's: 100


class ReviewNoteOut(BaseModel):
    """Why the draft needs a look (#209): the Inbox shows `inbox.review.<code>` with `params`."""

    code: str
    params: dict[str, str]


class DraftOut(BaseModel):
    id: int
    status: DraftStatus
    version: int
    source: DraftSource
    origin_text: str | None
    confidence: float | None
    review_notes: list[ReviewNoteOut]
    created_at: dt.datetime
    decided_at: dt.datetime | None
    bank_import_id: int | None = None  # the statement it was read from (#134)
    categorising: bool = False  # the model has yet to suggest its category (#137)
    proposal: ProposalOut | None = None  # a trade to record with the trade form (#139)
    has_photo: bool = False  # read from a receipt photo: GET /api/drafts/{id}/photo (#141)
    photo_text: str | None = None  # what the OCR model read from it (#156)
    lines: list[DraftLineOut]


class DraftDetail(DraftOut):
    versions: list[DraftVersionOut]


class DraftIn(BaseModel):
    source: DraftSource
    origin_text: str | None = None
    lines: list[TransactionIn]


class DraftLinesIn(BaseModel):
    lines: list[TransactionIn]


def get_repo(request: Request) -> DraftRepository:
    return DraftRepository(request.app.state.engine)


Repo = Annotated[DraftRepository, Depends(get_repo)]


def _line_in(line: LineInput) -> DraftLine:
    return DraftLine.model_validate(line, from_attributes=True)


def _out(stored: StoredDraft, repo: DraftRepository) -> DraftOut:
    d = stored.draft
    assert d.id is not None
    pending = d.status == "pending"
    return DraftOut(
        id=d.id,
        status=cast(DraftStatus, d.status),
        version=d.version,
        source=cast(DraftSource, d.source),
        origin_text=d.origin_text,
        confidence=d.confidence,
        review_notes=[ReviewNoteOut(code=n.code, params=n.params) for n in decode(d.review_note)],
        created_at=d.created_at,
        decided_at=d.decided_at,
        bank_import_id=d.bank_import_id,
        categorising=pending and d.suggestion == QUEUED,
        proposal=ProposalOut(**asdict(p)) if (p := load_proposal(d.proposal)) else None,
        has_photo=d.photo_file is not None,
        photo_text=d.photo_text,
        lines=[
            DraftLineOut(
                **_line_in(line).model_dump(),
                possible_duplicates=possible_duplicates(line, repo.near(line)) if pending else [],
            )
            for line in stored.lines
        ],
    )


def _detail(stored: StoredDraft, repo: DraftRepository) -> DraftDetail:
    return DraftDetail(
        **_out(stored, repo).model_dump(),
        versions=[
            DraftVersionOut(
                version=v.version,
                lines=[_line_in(line) for line in v.lines],
                author=cast(Author, v.author),
                created_at=v.created_at,
            )
            for v in stored.versions
        ],
    )


def _validated(lines: list[TransactionIn], catalog: Catalog) -> list[LineInput]:
    result = [LineInput(**line.model_dump()) for line in lines]
    for line in result:
        validate_line(line, catalog)
    return result


@router.get("")
def list_drafts(repo: Repo, status: DraftStatus | None = None) -> list[DraftOut]:
    return [_out(d, repo) for d in repo.by_status(status)]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_draft(data: DraftIn, repo: Repo, catalog: Cat) -> DraftDetail:
    lines = _validated(data.lines, catalog)
    return _detail(repo.create(lines, data.source, data.origin_text), repo)


@router.get("/{draft_id}")
def get_draft(draft_id: int, repo: Repo) -> DraftDetail:
    return _detail(repo.get(draft_id), repo)


@router.get(
    "/{draft_id}/photo",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}}}},
)
def get_photo(draft_id: int, repo: Repo, request: Request) -> Response:
    """The receipt photo a draft was read from, as kept by the poller (#141)."""
    store: ReceiptStore = request.app.state.photos
    name = repo.get(draft_id).draft.photo_file
    data = store.load(name) if name else None
    if data is not None and name and name.endswith(".pdf"):
        data = pdf_preview(data)  # a PDF is shown by its first page (#157)
    if data is None:
        raise NotFound(f"draft {draft_id} has no photo")
    return Response(data, media_type="image/jpeg")


@router.put("/{draft_id}/lines")
def edit_draft(draft_id: int, data: DraftLinesIn, repo: Repo, catalog: Cat) -> DraftDetail:
    lines = _validated(data.lines, catalog)
    # A Telegram draft goes back to the chat as its new version (ADR 0022).
    resend = repo.get(draft_id).draft.source in CHAT_SOURCES
    return _detail(repo.add_version(draft_id, lines, author="user", resend=resend), repo)


class ApproveManyIn(BaseModel):
    ids: list[int]


class NotApproved(BaseModel):
    draft_id: int
    key: str  # an i18n error key: why it stayed in the Inbox


class ApproveManyOut(BaseModel):
    approved: list[int]
    failed: list[NotApproved]


@router.post("/approve")
def approve_many(data: ApproveManyIn, request: Request, repo: Repo, catalog: Cat) -> ApproveManyOut:
    """ "Approva tutte" in one request (#261): run to the end on the server even if the page
    is closed; a draft that can't be approved stays, with why, and the others go on."""
    approved: list[int] = []
    failed: list[NotApproved] = []
    for draft_id in data.ids:
        try:
            repo.approve(draft_id, catalog)
        except DomainError as exc:
            failed.append(NotApproved(draft_id=draft_id, key=exc.key))
            continue
        approved.append(draft_id)
    if approved:
        # the parser learns from what the user approved
        safe_sync(request.app.state.examples, request.app.state.outages["ollama"])
    return ApproveManyOut(approved=approved, failed=failed)


@router.post("/{draft_id}/approve")
def approve_draft(draft_id: int, request: Request, repo: Repo, catalog: Cat) -> DraftDetail:
    approved = _detail(repo.approve(draft_id, catalog), repo)
    safe_sync(
        request.app.state.examples, request.app.state.outages["ollama"]
    )  # the parser learns from what the user approved
    return approved


@router.post("/{draft_id}/reject")
def reject_draft(draft_id: int, repo: Repo) -> DraftDetail:
    return _detail(repo.reject(draft_id), repo)
