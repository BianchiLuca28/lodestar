"""Read an uploaded bank statement (XLSX) and recognise its format (issue #134, ADR 0010, 0024).

Only cells come out of here: recognising the format and turning rows into lines is
`domain/bank_formats.py`. The file is read from memory and never stored.
"""

import datetime as dt
import io
import warnings
import zipfile
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass

import openpyxl
from openpyxl.workbook.workbook import Workbook as Book

from lodestar.domain.bank_formats import FORMATS, ColumnMap, Row, find_header, fits, header_of
from lodestar.domain.bank_formats import recognise as recognise_header
from lodestar.domain.errors import FieldError

SAMPLE_ROWS = 8  # shown to the user when mapping a new format
MAX_VALUES = 8  # a column with this many distinct texts at most may be a status column
KINDS = ("data", "numero", "testo")


@dataclass(frozen=True)
class Workbook:
    format: ColumnMap
    rows: list[Row]  # the recognised sheet's rows, as cells


@dataclass(frozen=True)
class Column:
    name: str
    kind: str  # data · numero · testo, comma-joined when mixed; vuota when nothing below


@dataclass(frozen=True)
class Table:
    """An unknown export's table, for the user to map its columns (#144): the user's own file,
    shown only to them and to the local model."""

    sheet: str
    header_row: int  # 1-based, as the spreadsheet numbers it
    columns: list[Column]
    rows: list[list[str | None]]  # the first rows, as text, one cell per column
    data_rows: int  # non-empty rows below the header
    values: dict[str, list[str]]  # text columns with few distinct values: maybe a status


@contextmanager
def _book(content: bytes) -> Iterator[Book]:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # e.g. print areas openpyxl can't set
            book = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except (OSError, zipfile.BadZipFile, KeyError, ValueError) as exc:
        raise FieldError("error.notXlsx", "file", "not a readable XLSX file") from exc
    try:
        yield book
    finally:
        book.close()


def read(
    content: bytes, formats: Sequence[ColumnMap] = FORMATS, chosen: ColumnMap | None = None
) -> Workbook:
    """The first sheet in a known format, or that `chosen` can read (every column it uses is in
    the header); FieldError on the "file" field otherwise."""
    with _book(content) as book:
        for sheet in book.worksheets:
            rows: list[Row] = list(sheet.iter_rows(values_only=True))
            if chosen is not None:
                titles = header_of(rows)
                if titles is not None and fits(chosen, titles):
                    return Workbook(chosen, rows)
                continue
            fmt = recognise_header(rows, formats)
            if fmt is not None:
                return Workbook(fmt, rows)
    if chosen is not None:
        raise FieldError("error.formatDoesNotFit", "file", f"no sheet has {chosen.label}'s columns")
    raise FieldError("error.unknownBankFormat", "file", "no sheet in a known bank format")


def _filled(value: object) -> bool:
    return value is not None and not (isinstance(value, str) and not value.strip())


def _kind(value: object) -> str:
    if isinstance(value, dt.date | dt.datetime):
        return "data"
    if isinstance(value, int | float) and not isinstance(value, bool):
        return "numero"
    return "testo"


def _shown(value: object) -> str | None:
    if not _filled(value):
        return None
    if isinstance(value, dt.datetime | dt.date):
        return f"{value:%d/%m/%Y}"
    return str(value).strip()


def table(content: bytes) -> Table:
    """The first sheet with a header row, its columns and first rows; FieldError when the file
    isn't an XLSX or no sheet has a table."""
    with _book(content) as book:
        for sheet in book.worksheets:
            rows: list[Row] = list(sheet.iter_rows(values_only=True))
            index = find_header(rows)
            if index is not None:
                return _table(sheet.title, index, rows)
    raise FieldError("error.noTable", "file", "no sheet has a header row")


def _table(name: str, index: int, rows: list[Row]) -> Table:
    header = rows[index]
    positions = [p for p, title in enumerate(header) if _filled(title)]
    body = [row for row in rows[index + 1 :] if any(map(_filled, row))]

    def cell(row: Row, position: int) -> object:
        return row[position] if position < len(row) else None

    columns, values = [], {}
    for position in positions:
        title = str(header[position]).strip()
        cells = [cell(row, position) for row in body if _filled(cell(row, position))]
        kinds = {_kind(c) for c in cells}
        columns.append(Column(title, ", ".join(k for k in KINDS if k in kinds) or "vuota"))
        texts = sorted({str(c).strip() for c in cells})
        if kinds == {"testo"} and len(texts) <= MAX_VALUES:
            values[title] = texts
    shown = [[_shown(cell(row, p)) for p in positions] for row in body[:SAMPLE_ROWS]]
    return Table(name, index + 1, columns, shown, len(body), values)
