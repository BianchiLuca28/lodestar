"""Bank formats as column maps, read into ledger lines by code (issue #134, ADR 0024).

A bank's export is described as data: the header that identifies it, which column holds the
date, the amount (one signed column, or money in and money out), the note and the details, and
which values make a row one to skip. Reading the rows is plain code, exact to the cent
(invariants 2 and 6): no model ever reads an amount. A row that can't be read is skipped with a
reason, never guessed.

Pure: it works on the cells as the adapter read them (numbers, dates, text).
"""

import datetime as dt
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from lodestar.domain.ledger import LineInput
from lodestar.domain.money import CENT

MIN_HEADER_CELLS = 3
ITALIAN_DATE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
FLOAT_NOISE = Decimal("0.000001")  # a spreadsheet's 0.30000000000000004 is 0.30

Cell = object
Row = Sequence[Cell]


@dataclass(frozen=True)
class ColumnMap:
    """How to read one bank's export. Column names as in its header, compared without
    surrounding spaces."""

    name: str  # stored on the import, e.g. "intesa"
    label: str  # shown to the user, e.g. "Intesa Sanpaolo"
    header: tuple[str, ...]  # the header row that identifies the format
    date: str
    note: str
    amount: str | None = None  # one signed column: negative = money out
    money_in: str | None = None  # or two columns, one filled per row
    money_out: str | None = None
    details: str | None = None  # long text kept as the draft's origin
    skip: Mapping[str, frozenset[str]] = field(default_factory=dict)  # column → values to skip
    skip_reason: str = "notBooked"


INTESA = ColumnMap(
    name="intesa",
    label="Intesa Sanpaolo",
    header=(
        "Data",
        "Operazione",
        "Dettagli",
        "Conto o carta",
        "Contabilizzazione",
        "Categoria",
        "Valuta",
        "Importo",
    ),  # fmt: skip
    date="Data",
    note="Operazione",
    amount="Importo",
    details="Dettagli",
    skip={"Contabilizzazione": frozenset({"NO"})},  # not booked yet: amount or date may change
)

FORMATS: tuple[ColumnMap, ...] = (INTESA,)


@dataclass(frozen=True)
class BankLine:
    """One movement read from a statement, before it becomes a draft."""

    row: int  # 1-based, as the spreadsheet numbers it
    day: dt.date
    amount: Decimal  # positive, 2 places
    from_account: str | None  # money out of the account
    to_account: str | None  # money into it
    note: str
    details: str | None

    def to_line(self) -> LineInput:
        """A draft line with no category yet: the user (or a suggestion, #137) picks it."""
        return LineInput(
            date=self.day,
            amount=self.amount,
            from_account=self.from_account,
            to_account=self.to_account,
            category="",
            subcategory=None,
            note=self.note,
            tag=None,
            exclude_from_stats=False,
        )


@dataclass(frozen=True)
class Skipped:
    row: int
    reason: str  # notBooked · zeroAmount · badDate · badAmount (i18n keys)


@dataclass(frozen=True)
class Statement:
    lines: list[BankLine]
    skipped: list[Skipped]


def _filled(value: Cell) -> bool:
    return value is not None and not (isinstance(value, str) and not value.strip())


def _text(value: Cell) -> str:
    return str(value).strip() if value is not None else ""


def find_header(rows: Sequence[Row]) -> int | None:
    """The index of the first row whose filled cells are all text, at least 3 and nearly as many
    as the widest row's: a table's column titles, below any preamble."""
    widest = max((sum(map(_filled, row)) for row in rows), default=0)
    for index, row in enumerate(rows):
        cells = [c for c in row if _filled(c)]
        if len(cells) >= max(MIN_HEADER_CELLS, widest - 2) and all(
            isinstance(c, str) for c in cells
        ):
            return index
    return None


def _titles(row: Row) -> tuple[str, ...]:
    return tuple(_text(c) for c in row if _filled(c))


def recognise(rows: Sequence[Row], formats: Sequence[ColumnMap] = FORMATS) -> ColumnMap | None:
    """The format whose header the file has, or None."""
    index = find_header(rows)
    if index is None:
        return None
    titles = _titles(rows[index])
    return next((f for f in formats if titles == f.header), None)


def _date(value: Cell) -> dt.date | None:
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    match = ITALIAN_DATE.match(_text(value))
    if match is None:
        return None
    try:
        return dt.date(int(match[3]), int(match[2]), int(match[1]))
    except ValueError:
        return None


def _money(value: Cell) -> Decimal | None:
    """An exact amount with at most 2 decimals, signed; None when it isn't one."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        exact = Decimal(str(value))
        rounded = exact.quantize(CENT)
        return rounded if abs(exact - rounded) < FLOAT_NOISE else None
    text = _text(value).replace("€", "").replace(" ", "").replace(" ", "")
    if not text:
        return None
    try:
        exact = Decimal(text.replace(".", "").replace(",", "."))
    except InvalidOperation:
        return None
    return exact.quantize(CENT) if exact == exact.quantize(CENT) else None


def _signed(cells: Mapping[str, Cell], fmt: ColumnMap) -> Decimal | None:
    if fmt.amount is not None:
        return _money(cells.get(fmt.amount))
    money_in = cells.get(fmt.money_in or "")
    money_out = cells.get(fmt.money_out or "")
    if _filled(money_in) == _filled(money_out):
        return None  # neither, or both: unclear
    if _filled(money_in):
        amount = _money(money_in)
        return abs(amount) if amount is not None else None
    amount = _money(money_out)
    return -abs(amount) if amount is not None else None


def read_statement(rows: Sequence[Row], fmt: ColumnMap, account: str) -> Statement:
    """Every movement below the header, as lines of `account`, and the rows skipped and why."""
    index = find_header(rows)
    if index is None:
        return Statement([], [])
    titles = [_text(c) for c in rows[index]]
    lines: list[BankLine] = []
    skipped: list[Skipped] = []
    for offset, row in enumerate(rows[index + 1 :], start=index + 2):
        if not any(map(_filled, row)):
            continue
        cells = {title: row[i] for i, title in enumerate(titles) if title and i < len(row)}
        if any(_text(cells.get(column)) in values for column, values in fmt.skip.items()):
            skipped.append(Skipped(offset, fmt.skip_reason))
            continue
        day = _date(cells.get(fmt.date))
        if day is None:
            skipped.append(Skipped(offset, "badDate"))
            continue
        amount = _signed(cells, fmt)
        if amount is None:
            skipped.append(Skipped(offset, "badAmount"))
            continue
        if amount == 0:
            skipped.append(Skipped(offset, "zeroAmount"))
            continue
        out = amount < 0
        lines.append(
            BankLine(
                row=offset,
                day=day,
                amount=abs(amount),
                from_account=account if out else None,
                to_account=None if out else account,
                note=_text(cells.get(fmt.note)),
                details=_text(cells.get(fmt.details)) or None if fmt.details else None,
            )
        )
    return Statement(lines, skipped)
