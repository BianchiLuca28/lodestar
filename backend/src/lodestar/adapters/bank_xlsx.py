"""Read an uploaded bank statement (XLSX) and recognise its format (issue #134, ADR 0010, 0024).

Only cells come out of here: recognising the format and turning rows into lines is
`domain/bank_formats.py`. The file is read from memory and never stored.
"""

import io
import warnings
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass

import openpyxl

from lodestar.domain.bank_formats import FORMATS, ColumnMap, Row, recognise
from lodestar.domain.errors import FieldError


@dataclass(frozen=True)
class Workbook:
    format: ColumnMap
    rows: list[Row]  # the recognised sheet's rows, as cells


def read(content: bytes, formats: Sequence[ColumnMap] = FORMATS) -> Workbook:
    """The first sheet in a known format; FieldError on the "file" field otherwise."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # e.g. print areas openpyxl can't set
            book = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except (OSError, zipfile.BadZipFile, KeyError, ValueError) as exc:
        raise FieldError("error.notXlsx", "file", "not a readable XLSX file") from exc
    try:
        for sheet in book.worksheets:
            rows: list[Row] = list(sheet.iter_rows(values_only=True))
            fmt = recognise(rows, formats)
            if fmt is not None:
                return Workbook(fmt, rows)
    finally:
        book.close()
    raise FieldError("error.unknownBankFormat", "file", "no sheet in a known bank format")
