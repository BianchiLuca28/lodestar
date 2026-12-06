"""Bank formats: the built-in column maps and those the user maps once, for a bank Lodestar
doesn't know (issue #144, design §4 flow 4, ADR 0024).

A new format is mapped in three steps, on the user's own file, read in memory and never stored:
detect (the header, the first rows and the local model's guess), preview (the first movements as
they would be drafted, read by the same code as every import), save (the label, the header and
the columns). Nothing reaches the ledger here: the import that follows creates drafts.
"""

import datetime as dt
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, ValidationError

from lodestar.adapters import bank_xlsx
from lodestar.adapters.db.bank_formats_repo import BankFormatRepository, SavedFormat
from lodestar.ai.graphs.guess_columns import guess_columns
from lodestar.api.transactions import ERRORS
from lodestar.domain.bank_formats import (
    FORMATS,
    ColumnMap,
    Columns,
    column_problems,
    mapping_problem,
    read_statement,
    saved_map,
)
from lodestar.domain.errors import Conflict, FieldError

router = APIRouter(prefix="/api/bank-formats", tags=["bank-formats"], responses=ERRORS)

MAX_BYTES = 10 * 1024 * 1024
PREVIEW_LINES = 10
FILE_BODY = {
    "requestBody": {
        "required": True,
        "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}},
    }
}


class ColumnsIO(BaseModel):
    """Which column holds what; names as in the file's header."""

    date: str
    note: str
    amount: str | None = None  # one signed column: negative = money out
    money_in: str | None = None  # or two, one filled per row
    money_out: str | None = None
    details: str | None = None
    hint: str | None = None  # the bank's own category
    status: str | None = None
    skip: list[str] = []  # the status values of rows not booked yet
    date_format: Literal["dmy", "mdy", "ymd"] = "dmy"
    decimal: Literal[",", "."] = ","

    def domain(self) -> Columns:
        return Columns(**(self.model_dump() | {"skip": tuple(self.skip)}))

    @classmethod
    def of(cls, columns: Columns) -> "ColumnsIO":
        return cls.model_validate({**columns.__dict__, "skip": list(columns.skip)})


class BankFormatOut(BaseModel):
    name: str  # as the upload's `format` takes it: "intesa", "saved-3"
    label: str
    id: int | None = None  # a saved format's; None for a built-in one
    header: list[str]
    columns: ColumnsIO | None = None  # a saved format's


class ColumnOut(BaseModel):
    name: str
    kind: str  # data · numero · testo (comma-joined when mixed) · vuota


class DetectOut(BaseModel):
    sheet: str
    header_row: int  # 1-based
    columns: list[ColumnOut]
    rows: list[list[str | None]]  # the first rows, as text, one cell per column
    data_rows: int
    values: dict[str, list[str]]  # text columns with few distinct values
    known: str | None = None  # the label of a format that already reads this file
    guess: ColumnsIO | None = None  # the local model's guess, valid for the file
    model_down: bool = False  # the model didn't answer: the form starts empty


class FormatPreviewLineOut(BaseModel):
    row: int
    date: dt.date
    amount: Decimal  # positive
    direction: Literal["out", "in"]  # money out of the account, or into it
    note: str


class FormatSkippedOut(BaseModel):
    row: int
    reason: str  # notBooked · zeroAmount · badDate · badAmount


class FormatPreviewOut(BaseModel):
    lines: list[FormatPreviewLineOut]  # the first movements, as they would be drafted
    movements: int  # all the movements the file has, read this way
    skipped: list[FormatSkippedOut]


class NewFormatIn(BaseModel):
    label: str = Field(min_length=1, max_length=60)
    header: list[str] = Field(min_length=1)
    columns: ColumnsIO


class RenameIn(BaseModel):
    label: str = Field(min_length=1, max_length=60)


def get_repo(request: Request) -> BankFormatRepository:
    return BankFormatRepository(request.app.state.engine)


Repo = Annotated[BankFormatRepository, Depends(get_repo)]


def known_formats(repo: BankFormatRepository) -> list[ColumnMap]:
    """The built-in maps first, then the user's: the order in which a file is recognised."""
    return [*FORMATS, *(f.map for f in repo.all())]


def _saved_out(saved: SavedFormat) -> BankFormatOut:
    return BankFormatOut(
        name=saved.map.name,
        label=saved.label,
        id=saved.id,
        header=list(saved.header),
        columns=ColumnsIO.of(saved.columns),
    )


async def _file(request: Request) -> bytes:
    content = await request.body()
    if not content or len(content) > MAX_BYTES:
        raise FieldError("error.notXlsx", "file", "empty or larger than 10 MB")
    return content


def _columns(raw: str, titles: list[str]) -> Columns:
    try:
        columns = ColumnsIO.model_validate_json(raw).domain()
    except ValidationError as exc:
        raise FieldError("error.badColumns", "columns", str(exc)) from exc
    problems = column_problems(columns, titles)
    if problems:
        raise FieldError("error.badColumns", "columns", "; ".join(problems))
    return columns


@router.get("")
def list_formats(repo: Repo) -> list[BankFormatOut]:
    """The built-in formats, then the user's, as offered at upload."""
    built_in = [BankFormatOut(name=f.name, label=f.label, header=list(f.header)) for f in FORMATS]
    return built_in + [_saved_out(f) for f in repo.all()]


@router.post("/detect", openapi_extra=FILE_BODY)
async def detect(request: Request, repo: Repo) -> DetectOut:
    """The file's table and the local model's guess at its columns: one call per file."""
    content = await _file(request)
    table = bank_xlsx.table(content)
    titles = [c.name for c in table.columns]
    known = next(
        (f.label for f in known_formats(repo) if f.header == tuple(titles)), None
    )  # fmt: skip
    guess, down = None, False
    try:
        found = await run_in_threadpool(guess_columns, request.app.state.parser, table)
        guess = ColumnsIO.of(found.columns) if found.columns else None
    except Exception:  # noqa: BLE001 — the model is off or broken: the user maps by hand
        down = True
    return DetectOut(
        sheet=table.sheet,
        header_row=table.header_row,
        columns=[ColumnOut(name=c.name, kind=c.kind) for c in table.columns],
        rows=table.rows,
        data_rows=table.data_rows,
        values=table.values,
        known=known,
        guess=guess,
        model_down=down,
    )


@router.post("/preview", openapi_extra=FILE_BODY)
async def preview(
    request: Request, columns: Annotated[str, Query(description="ColumnsIO as JSON")]
) -> FormatPreviewOut:
    """The first movements as these columns read them, by the code every import uses; a mapping
    that clearly doesn't read the file is refused with its reason. Nothing is saved."""
    content = await _file(request)
    table = bank_xlsx.table(content)
    titles = [c.name for c in table.columns]
    fmt = saved_map("preview", "preview", titles, _columns(columns, titles))
    workbook = bank_xlsx.read(content, chosen=fmt)
    statement = read_statement(workbook.rows, fmt, "account")
    problem = mapping_problem(statement)
    if problem is not None:
        raise FieldError(problem, "columns", "the columns don't read this file")
    lines = [
        FormatPreviewLineOut(row=line.row, date=line.day, amount=line.amount,
                       direction="out" if line.from_account else "in", note=line.note)
        for line in statement.lines[:PREVIEW_LINES]
    ]  # fmt: skip
    return FormatPreviewOut(
        lines=lines,
        movements=len(statement.lines),
        skipped=[FormatSkippedOut(row=s.row, reason=s.reason) for s in statement.skipped],
    )


def _unique(repo: BankFormatRepository, label: str, header: tuple[str, ...] | None,
            but: int | None = None) -> None:  # fmt: skip
    others = [f for f in known_formats(repo) if f.name != f"saved-{but}"]
    if any(f.label.casefold() == label.casefold() for f in others):
        raise Conflict("error.formatNameTaken", f"a format is already named {label!r}")
    if header is not None and any(f.header == header for f in others):
        raise Conflict("error.formatHeaderTaken", "a format already has this header")


@router.post("", status_code=status.HTTP_201_CREATED)
def save_format(body: NewFormatIn, repo: Repo) -> BankFormatOut:
    """Save the user's columns under a name: a file with this header is recognised from now on."""
    label = body.label.strip()
    header = tuple(t.strip() for t in body.header)
    columns = body.columns.domain()
    problems = column_problems(columns, header)
    if not label or problems:
        raise FieldError("error.badColumns", "columns", "; ".join(problems) or "no name")
    _unique(repo, label, header)
    return _saved_out(repo.add(label, header, columns))


@router.patch("/{format_id}")
def rename_format(format_id: int, body: RenameIn, repo: Repo) -> BankFormatOut:
    label = body.label.strip()
    if not label:
        raise FieldError("error.badColumns", "label", "no name")
    _unique(repo, label, None, but=format_id)
    return _saved_out(repo.rename(format_id, label))


@router.delete("/{format_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_format(format_id: int, repo: Repo) -> Response:
    """Imports made with it keep their drafts and report."""
    repo.delete(format_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
