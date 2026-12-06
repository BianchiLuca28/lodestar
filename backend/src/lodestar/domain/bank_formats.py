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

from lodestar.domain.drafts import DUPLICATE_WINDOW
from lodestar.domain.ledger import LineInput
from lodestar.domain.money import CENT

MIN_HEADER_CELLS = 3
DAY_FIRST = re.compile(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$")  # dmy, or mdy
YEAR_FIRST = re.compile(r"^(\d{4})[/.-](\d{1,2})[/.-](\d{1,2})$")
DATE_FORMATS = ("dmy", "mdy", "ymd")  # how a date written as text reads
DECIMALS = (",", ".")  # the decimal mark of an amount written as text: "1.234,56", "1,234.56"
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
    hint: str | None = None  # the bank's own category: a hint for the suggestion (#137)
    skip: Mapping[str, frozenset[str]] = field(default_factory=dict)  # column → values to skip
    skip_reason: str = "notBooked"
    booked: tuple[str, str] | None = None  # (column, value): any other value is not booked yet
    # (column, ((start, kind), …)): investment movements, read apart by kind (#138, #139)
    securities: tuple[str, tuple[tuple[str, str], ...]] | None = None
    balance_label: str | None = None  # the preamble cell with the final balance, "Saldo Finale"
    period_end: str | None = None  # a pattern for the period's last day in the preamble
    date_format: str = "dmy"  # dates written as text: dmy · mdy · ymd; a time after is ignored
    decimal: str = ","  # amounts written as text: "1.234,56" (",") or "1,234.56" (".")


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
    hint="Categoria",
    skip={"Contabilizzazione": frozenset({"NO"})},  # not booked yet: amount or date may change
)

FINECO = ColumnMap(
    name="fineco",
    label="Fineco",
    header=(
        "Data_Operazione",
        "Data_Valuta",
        "Entrate",
        "Uscite",
        "Descrizione",
        "Descrizione_Completa",
        "Stato",
    ),  # fmt: skip
    date="Data_Operazione",
    note="Descrizione",
    money_in="Entrate",
    money_out="Uscite",
    details="Descrizione_Completa",
    booked=("Stato", "Contabilizzato"),
    # The current account's own stamp duty ("Imposta bollo conto corrente") is a bank cost,
    # drafted like any fee (the user's decision, 04/12/2026); the securities account's is not.
    securities=(
        "Descrizione",
        (
            ("Compravendita Titoli", "trade"),  # a purchase or a sale, at settlement
            ("Stacco Cedole", "coupon"),  # gross
            ("Ritenuta su Cedole", "couponTax"),  # its withholding, same day
            ("Imposta bollo dossier titoli", "stampDuty"),
            ("Rimborso Titoli", "redemption"),
            ("Dividendi", "dividend"),
            ("Ritenuta su Dividendi", "dividendTax"),
        ),
    ),
    balance_label="Saldo Finale",
    period_end=r"\bAl:\s*(\d{1,2}/\d{1,2}/\d{4})",
)

FORMATS: tuple[ColumnMap, ...] = (INTESA, FINECO)


@dataclass(frozen=True)
class Proposal:
    """A trade the bank's export shows and the ledger doesn't have yet (#139): the user records
    it with the trade form, pre-filled with these values, instead of approving a plain line."""

    kind: str  # trade · redemption
    side: str  # buy · sell
    instrument_id: int | None  # None: not recognised, the user picks it
    quantity: Decimal | None  # bonds: nominal; ETFs: units
    price: Decimal | None  # known only for a redemption: 100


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
    hint: str | None = None  # the bank's own category, e.g. "Ristoranti e bar"
    # Known in code for investment movements (#139); otherwise empty, for a suggestion (#137)
    category: str = ""
    subcategory: str | None = None
    exclude_from_stats: bool = False
    review_note: str | None = None
    proposal: Proposal | None = None

    def to_line(self) -> LineInput:
        """A draft line; with no category yet, the user (or a suggestion, #137) picks it."""
        return LineInput(
            date=self.day,
            amount=self.amount,
            from_account=self.from_account,
            to_account=self.to_account,
            category=self.category,
            subcategory=self.subcategory,
            note=self.note,
            tag=None,
            exclude_from_stats=self.exclude_from_stats,
        )


@dataclass(frozen=True)
class Skipped:
    row: int
    # notBooked · zeroAmount · badDate · badAmount · inLedger · inInbox · inTrades · inNet
    # (i18n keys); inNet: a withholding, included in its coupon's or dividend's net line
    reason: str
    ref: int | None = None  # inLedger: the ledger line; inInbox: the draft


@dataclass(frozen=True)
class SecurityMovement:
    """An investment movement (#139): never an ordinary line (ADR 0023)."""

    row: int
    day: dt.date
    amount: Decimal  # signed: negative = money out of the account
    kind: str  # trade · coupon · couponTax · stampDuty · redemption · dividend · dividendTax
    text: str  # the bank's details, e.g. "Ced.su 2.500,000 BTP-15NV32 2,5%"


@dataclass(frozen=True)
class FinalBalance:
    """The balance the bank states at the end of the export's period (#138)."""

    day: dt.date
    amount: Decimal  # signed: an overdraft is negative


@dataclass(frozen=True)
class Statement:
    lines: list[BankLine]
    skipped: list[Skipped]
    final_balance: FinalBalance | None = None
    securities: list[SecurityMovement] = field(default_factory=list)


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


def header_of(rows: Sequence[Row]) -> tuple[str, ...] | None:
    """The column titles of the file's header row, or None when it has none."""
    index = find_header(rows)
    return None if index is None else _titles(rows[index])


@dataclass(frozen=True)
class Columns:
    """A new format's columns, as the user picks them, pre-filled by the model's guess (#144)."""

    date: str
    note: str
    amount: str | None = None  # one signed column: negative = money out
    money_in: str | None = None  # or two columns, one filled per row
    money_out: str | None = None
    details: str | None = None
    hint: str | None = None  # the bank's own category
    status: str | None = None  # a column whose values say a row is not booked yet
    skip: tuple[str, ...] = ()  # its values that make a row one to skip
    date_format: str = "dmy"
    decimal: str = ","


def column_problems(columns: Columns, titles: Sequence[str]) -> list[str]:
    """What is wrong with `columns` for a file with these column titles, in words a model can
    act on; empty when they can be saved."""
    problems: list[str] = []
    roles = {
        "date": columns.date, "note": columns.note, "amount": columns.amount,
        "money_in": columns.money_in, "money_out": columns.money_out,
        "details": columns.details, "hint": columns.hint, "status": columns.status,
    }  # fmt: skip
    for role, name in roles.items():
        if name is not None and name not in titles:
            problems.append(f"{role}: {name!r} is not a column of the file")
    two = columns.money_in is not None and columns.money_out is not None
    if columns.amount is None and not two:
        problems.append(
            "amount: choose one signed amount column, or both a money-in and a money-out column"
        )
    elif columns.amount is not None and (columns.money_in or columns.money_out):
        problems.append("amount: one signed column or money in and out, not both")
    elif two and columns.money_in == columns.money_out:
        problems.append("amount: money in and money out are one column")
    if columns.date in (columns.amount, columns.money_in, columns.money_out):
        problems.append("date: the same column as the amount")
    if columns.skip and columns.status is None:
        problems.append("skip: values to skip need a status column")
    if columns.date_format not in DATE_FORMATS:
        problems.append(f"date_format: one of {', '.join(DATE_FORMATS)}")
    if columns.decimal not in DECIMALS:
        problems.append("decimal: ',' or '.'")
    return problems


def saved_map(name: str, label: str, header: Sequence[str], columns: Columns) -> ColumnMap:
    """The user's columns as a column map, read like the built-in ones."""
    skip = {columns.status: frozenset(columns.skip)} if columns.status and columns.skip else {}
    return ColumnMap(
        name=name,
        label=label,
        header=tuple(header),
        date=columns.date,
        note=columns.note,
        amount=columns.amount,
        money_in=columns.money_in,
        money_out=columns.money_out,
        details=columns.details,
        hint=columns.hint,
        skip=skip,
        date_format=columns.date_format,
        decimal=columns.decimal,
    )


def fits(fmt: ColumnMap, titles: Sequence[str]) -> bool:
    """Every column the map reads is in the header: a format the user chose at upload reads a
    file even when the bank added a column."""
    used = [fmt.date, fmt.note, fmt.amount, fmt.money_in, fmt.money_out, fmt.details, fmt.hint,
            *fmt.skip, fmt.booked[0] if fmt.booked else None]  # fmt: skip
    return all(name in titles for name in used if name is not None)


def mapping_problem(statement: Statement) -> str | None:
    """An i18n key when the columns clearly don't read the file: most rows have no readable date
    or amount, or no row is read at all. A few odd rows (a totals line) are only skipped."""
    bad_dates = sum(1 for s in statement.skipped if s.reason == "badDate")
    bad_amounts = sum(1 for s in statement.skipped if s.reason == "badAmount")
    read = len(statement.lines) + len(statement.securities)
    total = read + bad_dates + bad_amounts
    if bad_dates * 2 > total:
        return "error.mapBadDates"
    if bad_amounts * 2 > total:
        return "error.mapBadAmounts"
    if read == 0:
        return "error.mapReadsNothing"
    return None


def _date(value: Cell, date_format: str = "dmy") -> dt.date | None:
    """A date cell, or a date written as text in `date_format`, with or without a time."""
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    text = _text(value).replace("T", " ").split(" ")[0]
    match = (YEAR_FIRST if date_format == "ymd" else DAY_FIRST).match(text)
    if match is None:
        return None
    first, second, third = (int(part) for part in match.groups())
    if date_format == "ymd":
        year, month, day = first, second, third
    elif date_format == "mdy":
        year, month, day = third, first, second
    else:
        year, month, day = third, second, first
    try:
        return dt.date(year, month, day)
    except ValueError:
        return None


def _number(decimal: str) -> re.Pattern[str]:
    """A signed number with `decimal` as its mark and the other one, if any, grouping thousands:
    "-1.234,56" for ",", "-1,234.56" for "."."""
    group = re.escape("." if decimal == "," else ",")
    mark = re.escape(decimal)
    return re.compile(rf"^[+-]?(\d{{1,3}}({group}\d{{3}})+|\d+)({mark}\d+)?$")


NUMBERS = {decimal: _number(decimal) for decimal in DECIMALS}


def _money(value: Cell, decimal: str = ",") -> Decimal | None:
    """An exact amount with at most 2 decimals, signed; None when it isn't one."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        exact = Decimal(str(value))
        rounded = exact.quantize(CENT)
        return rounded if abs(exact - rounded) < FLOAT_NOISE else None
    text = _text(value).replace("€", "").replace(" ", "").replace(" ", "")
    if not NUMBERS.get(decimal, NUMBERS[","]).match(text):
        return None
    group = "." if decimal == "," else ","
    try:
        exact = Decimal(text.replace(group, "").replace(decimal, "."))
    except InvalidOperation:
        return None
    return exact.quantize(CENT) if exact == exact.quantize(CENT) else None


def _signed(cells: Mapping[str, Cell], fmt: ColumnMap) -> Decimal | None:
    if fmt.amount is not None:
        return _money(cells.get(fmt.amount), fmt.decimal)
    money_in = cells.get(fmt.money_in or "")
    money_out = cells.get(fmt.money_out or "")
    if _filled(money_in) == _filled(money_out):
        return None  # neither, or both: unclear
    if _filled(money_in):
        amount = _money(money_in, fmt.decimal)
        return abs(amount) if amount is not None else None
    amount = _money(money_out, fmt.decimal)
    return -abs(amount) if amount is not None else None


def _final_balance(preamble: Sequence[Row], fmt: ColumnMap) -> FinalBalance | None:
    """The final balance and the period's last day, both written in the preamble's text."""
    if fmt.balance_label is None or fmt.period_end is None:
        return None
    texts = [_text(c) for row in preamble for c in row if isinstance(c, str)]
    amount = day = None
    for text in texts:
        if text.startswith(fmt.balance_label):
            value = text.removeprefix(fmt.balance_label).lstrip(" :").replace("−", "-")
            negative = value.startswith("-")
            money = _money(value.lstrip("-"))
            amount = -money if negative and money is not None else money
        if (match := re.search(fmt.period_end, text)) is not None:
            day = _date(match[1])
    return FinalBalance(day, amount) if amount is not None and day is not None else None


def _security_kind(cells: Mapping[str, Cell], fmt: ColumnMap) -> str | None:
    if fmt.securities is None:
        return None
    column, kinds = fmt.securities
    text = _text(cells.get(column)).lower()
    return next((kind for start, kind in kinds if text.startswith(start.lower())), None)


def read_statement(rows: Sequence[Row], fmt: ColumnMap, account: str) -> Statement:
    """Every movement below the header, as lines of `account`, the rows skipped and why, and
    the final balance when the bank states one."""
    index = find_header(rows)
    if index is None:
        return Statement([], [])
    titles = [_text(c) for c in rows[index]]
    lines: list[BankLine] = []
    skipped: list[Skipped] = []
    securities: list[SecurityMovement] = []
    for offset, row in enumerate(rows[index + 1 :], start=index + 2):
        if not any(map(_filled, row)):
            continue
        cells = {title: row[i] for i, title in enumerate(titles) if title and i < len(row)}
        if any(_text(cells.get(column)) in values for column, values in fmt.skip.items()):
            skipped.append(Skipped(offset, fmt.skip_reason))
            continue
        if fmt.booked is not None and _text(cells.get(fmt.booked[0])) != fmt.booked[1]:
            skipped.append(Skipped(offset, "notBooked"))
            continue
        day = _date(cells.get(fmt.date), fmt.date_format)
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
        if (kind := _security_kind(cells, fmt)) is not None:
            text = _text(cells.get(fmt.details)) if fmt.details else ""
            securities.append(
                SecurityMovement(offset, day, amount, kind, text or _text(cells.get(fmt.note)))
            )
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
                hint=_text(cells.get(fmt.hint)) or None if fmt.hint else None,
            )
        )
    return Statement(lines, skipped, _final_balance(rows[:index], fmt), securities)


@dataclass(frozen=True)
class Known:
    """A movement already recorded: a ledger line, or a line of a draft in the Inbox."""

    id: int  # the transaction's, or the draft's
    day: dt.date
    amount: Decimal
    from_account: str | None
    to_account: str | None


@dataclass(frozen=True)
class Reconciled:
    new: list[BankLine]  # to draft
    to_check: int  # of those, how many look like a ledger line ("possibile duplicato")
    skipped: list[Skipped]  # already in the ledger or in the Inbox


def _same_side(line: BankLine, known: Known, account: str) -> bool:
    """The known line moves money the same way through the account: out of it, or into it."""
    if line.from_account == account:
        return known.from_account == account
    return known.to_account == account


def _close(line: BankLine, known: Known) -> bool:
    return known.amount == line.amount and abs(known.day - line.day) <= DUPLICATE_WINDOW


def _touches(known: Known, account: str) -> bool:
    return account in (known.from_account, known.to_account)


def reconcile(
    lines: Sequence[BankLine], ledger: Sequence[Known], inbox: Sequence[Known], account: str
) -> Reconciled:
    """Which movements are already recorded (issue #135; ADR 0010: same account, same amount,
    date within ±2 days). A movement is skipped when exactly one ledger line moves the same money
    the same way and no other movement of this file took it; otherwise, when a draft in the
    Inbox does (closest date first); otherwise it is drafted. Each recorded line absorbs one
    movement at most. A drafted movement still near a ledger line (two candidates, the other
    direction, or a line another movement took) counts as to check: the Inbox flags it."""
    taken_ledger: set[int] = set()
    taken_inbox: set[int] = set()
    new: list[BankLine] = []
    skipped: list[Skipped] = []
    for line in lines:
        candidates = [
            k for k in ledger
            if k.id not in taken_ledger and _close(line, k) and _same_side(line, k, account)
        ]  # fmt: skip
        if len(candidates) == 1:
            taken_ledger.add(candidates[0].id)
            skipped.append(Skipped(line.row, "inLedger", candidates[0].id))
            continue
        if not candidates:
            drafts = sorted(
                (k for k in inbox
                 if k.id not in taken_inbox and _close(line, k) and _same_side(line, k, account)),
                key=lambda k: (abs(k.day - line.day), k.id),
            )  # fmt: skip
            if drafts:
                taken_inbox.add(drafts[0].id)
                skipped.append(Skipped(line.row, "inInbox", drafts[0].id))
                continue
        new.append(line)
    to_check = sum(
        1 for line in new if any(_close(line, k) and _touches(k, account) for k in ledger)
    )
    return Reconciled(new, to_check, skipped)
