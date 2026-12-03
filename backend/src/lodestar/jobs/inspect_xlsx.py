"""Print the structure of a bank's XLSX export, never its values (issue #133).

For designing a bank's parser without its data leaving the user's machine: per sheet, the
header row (found after any preamble, which is counted but not shown), each column's name and
the kinds of value under it (data, numero, testo, vuota), and how many data rows follow. Only
the header row's own text is printed.

Usage: python -m lodestar.jobs.inspect_xlsx FILE
"""

import argparse
import datetime as dt
import sys
import warnings
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import openpyxl
from openpyxl.utils import get_column_letter

EXIT_OK, EXIT_INVALID = 0, 1
MIN_HEADER_CELLS = 3
KINDS = ("data", "numero", "testo")


@dataclass(frozen=True)
class Column:
    letter: str
    name: str
    kind: str  # data · numero · testo, comma-joined when mixed; vuota when nothing below


@dataclass(frozen=True)
class Sheet:
    name: str
    header_row: int | None  # 1-based; None when no row looks like a header
    columns: tuple[Column, ...]
    data_rows: int  # non-empty rows below the header


def _filled(value: object) -> bool:
    return value is not None and not (isinstance(value, str) and not value.strip())


def _kind(value: object) -> str:
    if isinstance(value, dt.date | dt.datetime):
        return "data"
    if isinstance(value, int | float) and not isinstance(value, bool):
        return "numero"
    return "testo"


def _header_index(rows: Sequence[Sequence[object]]) -> int | None:
    """The first row whose filled cells are all text and are at least 3, and at least as many
    as the widest row's filled cells minus a few: the column titles of a table."""
    widest = max((sum(map(_filled, row)) for row in rows), default=0)
    for index, row in enumerate(rows):
        cells = [c for c in row if _filled(c)]
        if len(cells) >= max(MIN_HEADER_CELLS, widest - 2) and all(
            isinstance(c, str) for c in cells
        ):
            return index
    return None


def _sheet(name: str, rows: list[tuple[object, ...]]) -> Sheet:
    index = _header_index(rows)
    if index is None:
        return Sheet(name, None, (), 0)
    header = rows[index]
    body = [row for row in rows[index + 1 :] if any(map(_filled, row))]
    columns = []
    for position, title in enumerate(header):
        if not _filled(title):
            continue
        kinds = {
            _kind(row[position]) for row in body if position < len(row) and _filled(row[position])
        }
        kind = ", ".join(k for k in KINDS if k in kinds) or "vuota"
        columns.append(Column(get_column_letter(position + 1), str(title).strip(), kind))
    return Sheet(name, index + 1, tuple(columns), len(body))


def inspect(path: Path) -> list[Sheet]:
    """Every sheet's structure. Raises ValueError when the file isn't a readable XLSX."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # e.g. print areas openpyxl can't set
            workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except (OSError, zipfile.BadZipFile, KeyError, ValueError) as exc:
        raise ValueError(
            f"{path.name}: non è un file XLSX leggibile ({exc.__class__.__name__})"
        ) from exc
    try:
        return [
            _sheet(ws.title, list(ws.iter_rows(values_only=True))) for ws in workbook.worksheets
        ]
    finally:
        workbook.close()


def render(sheets: Sequence[Sheet]) -> str:
    lines = []
    for sheet in sheets:
        if sheet.header_row is None:
            lines.append(f'Foglio "{sheet.name}": nessuna intestazione riconosciuta')
            continue
        lines.append(
            f'Foglio "{sheet.name}": {sheet.header_row - 1} righe prima dell\'intestazione '
            f"(riga {sheet.header_row}), {sheet.data_rows} righe di dati"
        )
        width = max(len(c.name) for c in sheet.columns)
        lines.extend(f"  {c.letter:<3} {c.name:<{width}}  {c.kind}" for c in sheet.columns)
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # Windows consoles default to cp1252
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8")
    try:
        sheets = inspect(args.file)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return EXIT_INVALID
    print(render(sheets))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
