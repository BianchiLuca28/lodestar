"""Ledger API: list, create, update, delete transactions (design §5, §8 Movimenti)."""

import datetime as dt
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from pydantic import BaseModel

from lodestar.adapters.db.idempotency_repo import once
from lodestar.adapters.db.tables import Transaction
from lodestar.adapters.db.transactions_repo import (
    OLDEST_FIRST,
    Filters,
    Sort,
    SortKey,
    TransactionRepository,
)
from lodestar.adapters.export.ledger_export import to_csv, to_xlsx
from lodestar.api.errors import ErrorResponse
from lodestar.config.catalog import catalog_of
from lodestar.config.models import AppConfig
from lodestar.domain.direction import Direction, direction_of
from lodestar.domain.ledger import Catalog, LineInput, validate_line
from lodestar.domain.money import from_cents
from lodestar.jobs.parse_inbound import safe_sync

ERRORS: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorResponse},
    409: {"model": ErrorResponse},
    422: {"model": ErrorResponse},
}
router = APIRouter(prefix="/api/transactions", tags=["transactions"], responses=ERRORS)


class TransactionIn(BaseModel):
    date: dt.date
    amount: Decimal
    from_account: str | None = None
    to_account: str | None = None
    category: str
    subcategory: str | None = None
    note: str | None = None
    tag: str | None = None
    exclude_from_stats: bool = False


class TransactionPatch(BaseModel):
    date: dt.date | None = None
    amount: Decimal | None = None
    from_account: str | None = None
    to_account: str | None = None
    category: str | None = None
    subcategory: str | None = None
    note: str | None = None
    tag: str | None = None
    exclude_from_stats: bool | None = None


class TransactionOut(TransactionIn):
    id: int
    direction: Direction
    source: str
    created_at: dt.datetime
    trade_id: int | None = None  # the trade that owns this line: read-only here (ADR 0023)


class TransactionPage(BaseModel):
    items: list[TransactionOut]
    total: int


def get_repo(request: Request) -> TransactionRepository:
    return TransactionRepository(request.app.state.engine)


def get_catalog(request: Request) -> Catalog:
    config: AppConfig = request.app.state.config
    return catalog_of(config)


Repo = Annotated[TransactionRepository, Depends(get_repo)]
Cat = Annotated[Catalog, Depends(get_catalog)]


def to_out(row: Transaction, trade_id: int | None = None) -> TransactionOut:
    assert row.id is not None
    return TransactionOut(
        id=row.id,
        date=row.date,
        amount=from_cents(row.amount_cents),
        from_account=row.from_account,
        to_account=row.to_account,
        category=row.category,
        subcategory=row.subcategory,
        note=row.note,
        tag=row.tag,
        exclude_from_stats=row.exclude_from_stats,
        direction=direction_of(row.from_account, row.to_account),
        source=row.source,
        created_at=row.created_at,
        trade_id=trade_id,
    )


def _line(data: TransactionIn) -> LineInput:
    return LineInput(**data.model_dump())


Order = Literal["asc", "desc"]


@router.get("")
def list_transactions(
    repo: Repo,
    date_from: dt.date | None = None,
    date_to: dt.date | None = None,
    account: str | None = None,
    category: str | None = None,
    tag: str | None = None,
    q: str | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    sort: SortKey = "date",
    order: Order = "desc",
) -> TransactionPage:
    filters = Filters(date_from, date_to, account, category, tag, q)
    rows, total = repo.list(filters, limit, offset, Sort(sort, order == "desc"))
    owners = repo.trades_of([r.id for r in rows if r.id is not None])
    return TransactionPage(
        items=[to_out(r, owners.get(r.id) if r.id else None) for r in rows], total=total
    )


@router.post("", status_code=status.HTTP_201_CREATED)
def create_transaction(
    data: TransactionIn,
    request: Request,
    repo: Repo,
    catalog: Cat,
    idempotency_key: Annotated[str | None, Header()] = None,
) -> TransactionOut:
    """`Idempotency-Key`: the form's key; sent again (a retry), the first answer (#261)."""
    line = _line(data)
    validate_line(line, catalog)
    return once(request.app.state.engine, "transactions", idempotency_key, TransactionOut,
                lambda: to_out(repo.add(line, source="manual")))  # fmt: skip


EXPORT_TYPES = {
    "csv": "text/csv; charset=utf-8",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


@router.get(
    "/export",
    response_class=Response,
    responses={200: {"content": {t: {} for t in EXPORT_TYPES.values()}}},
)
def export_transactions(
    repo: Repo,
    format: Literal["csv", "xlsx"] = "csv",
    date_from: dt.date | None = None,
    date_to: dt.date | None = None,
    account: str | None = None,
    category: str | None = None,
    tag: str | None = None,
    q: str | None = None,
    sort: SortKey | None = None,
    order: Order = "asc",
) -> Response:
    """The filtered ledger as a download, in the order on screen (oldest first if none was
    chosen); the CSV re-imports through the initial import."""
    order_by = Sort(sort, order == "desc") if sort else OLDEST_FIRST
    rows = repo.all_matching(Filters(date_from, date_to, account, category, tag, q), order_by)
    content = to_csv(rows) if format == "csv" else to_xlsx(rows)
    filename = f"lodestar-movimenti-{dt.date.today().isoformat()}.{format}"
    return Response(
        content=content,
        media_type=EXPORT_TYPES[format],
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.patch("/{transaction_id}")
def update_transaction(
    transaction_id: int, patch: TransactionPatch, request: Request, repo: Repo, catalog: Cat
) -> TransactionOut:
    current = to_out(repo.get(transaction_id))
    merged = TransactionIn.model_validate(
        current.model_dump() | patch.model_dump(exclude_unset=True)
    )
    line = _line(merged)
    validate_line(line, catalog)
    updated = to_out(repo.update(transaction_id, line))
    safe_sync(
        request.app.state.examples, request.app.state.outages["ollama"]
    )  # an edited note re-teaches the parser
    return updated


@router.delete("/{transaction_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_transaction(transaction_id: int, repo: Repo) -> Response:
    repo.delete(transaction_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
