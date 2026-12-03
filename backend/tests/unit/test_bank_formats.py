"""Bank formats as column maps, read into ledger lines by code (issue #134, ADR 0024)."""

import datetime as dt
from decimal import Decimal

from lodestar.domain.bank_formats import (
    FORMATS,
    INTESA,
    BankLine,
    ColumnMap,
    Skipped,
    find_header,
    read_statement,
    recognise,
)

ACCOUNT = "Banca Aurora"
HEADER = ("Data", "Operazione", "Dettagli", "Conto o carta", "Contabilizzazione", "Categoria ",
          "Valuta", "Importo")  # fmt: skip


def intesa(*rows: tuple[object, ...]) -> list[tuple[object, ...]]:
    preamble: list[tuple[object, ...]] = [
        (None, "Conti e Carte:", "Conto 1000 / 00001234"),
        (None, "I movimenti selezionati sono:", 2.0, "Tipo operazione: "),
        (),
    ]
    return [*preamble, HEADER, *rows, (None,) * 8]


def row(day: object, operation: str, amount: object, booked: str = "SI") -> tuple[object, ...]:
    return (day, operation, f"Dettagli di {operation}", "Conto 1000/00001234", booked,
            "Altre uscite", "EUR", amount)  # fmt: skip


def test_the_header_is_found_below_the_preamble() -> None:
    assert find_header(intesa()) == 3


def test_a_format_is_recognised_by_its_header() -> None:
    assert recognise(intesa()) == INTESA
    assert recognise([("Data", "Descrizione", "Importo")]) is None
    assert INTESA in FORMATS


def test_money_out_is_an_expense_and_money_in_an_income() -> None:
    result = read_statement(
        intesa(
            row(dt.datetime(2026, 11, 12), "Coop Bologna", -61.27),
            row(dt.datetime(2026, 10, 27), "Stipendio O Pensione", 2150.0),
        ),
        INTESA,
        ACCOUNT,
    )
    assert result.lines == [
        BankLine(5, dt.date(2026, 11, 12), Decimal("61.27"), ACCOUNT, None, "Coop Bologna",
                 "Dettagli di Coop Bologna"),
        BankLine(6, dt.date(2026, 10, 27), Decimal("2150.00"), None, ACCOUNT,
                 "Stipendio O Pensione", "Dettagli di Stipendio O Pensione"),
    ]  # fmt: skip
    assert result.skipped == []


def test_amounts_are_exact_cents_from_numbers_and_italian_text() -> None:
    result = read_statement(
        intesa(
            row(dt.datetime(2026, 11, 1), "Float", -0.1 - 0.2),  # 0.30000000000000004
            row("03/11/2026", "Testo", "-1.234,56"),
        ),
        INTESA,
        ACCOUNT,
    )
    assert [(line.day, line.amount) for line in result.lines] == [
        (dt.date(2026, 11, 1), Decimal("0.30")),
        (dt.date(2026, 11, 3), Decimal("1234.56")),
    ]


def test_rows_that_cannot_be_read_are_skipped_with_their_reason() -> None:
    result = read_statement(
        intesa(
            row(dt.datetime(2026, 11, 20), "Non contabilizzato", -23.40, booked="NO"),
            row(dt.datetime(2026, 11, 19), "Zero", 0.0),
            row("ieri", "Data strana", -5.0),
            row(dt.datetime(2026, 11, 18), "Importo strano", "dieci euro"),
            row(dt.datetime(2026, 11, 17), "Troppi decimali", -1.005),
        ),
        INTESA,
        ACCOUNT,
    )
    assert result.lines == []
    assert result.skipped == [
        Skipped(5, "notBooked"),
        Skipped(6, "zeroAmount"),
        Skipped(7, "badDate"),
        Skipped(8, "badAmount"),
        Skipped(9, "badAmount"),
    ]


IN_OUT = ColumnMap(
    name="in_out",
    label="Banca di prova",
    header=("Data", "Entrate", "Uscite", "Descrizione"),
    date="Data",
    money_in="Entrate",
    money_out="Uscite",
    note="Descrizione",
)


def test_a_format_with_money_in_and_out_columns() -> None:
    rows = [
        ("Data", "Entrate", "Uscite", "Descrizione"),
        (dt.datetime(2026, 11, 3), 650, None, "Bonifico"),
        (dt.datetime(2026, 10, 7), None, -4, "Imposta bollo"),
        (dt.datetime(2026, 10, 6), 5, -4, "Entrambe"),
    ]
    result = read_statement(rows, IN_OUT, "Broker Orsa")
    assert [(r.amount, r.from_account, r.to_account) for r in result.lines] == [
        (Decimal("650.00"), None, "Broker Orsa"),
        (Decimal("4.00"), "Broker Orsa", None),
    ]
    assert result.skipped == [Skipped(4, "badAmount")]  # in and out on one row: unclear


def test_a_line_becomes_a_draft_line_to_categorise() -> None:
    line = BankLine(5, dt.date(2026, 11, 12), Decimal("61.27"), ACCOUNT, None, "Coop", "Carta")
    draft = line.to_line()
    assert (draft.date, draft.amount, draft.from_account, draft.to_account) == (
        dt.date(2026, 11, 12),
        Decimal("61.27"),
        ACCOUNT,
        None,
    )
    assert (draft.category, draft.subcategory, draft.note, draft.exclude_from_stats) == (
        "",
        None,
        "Coop",
        False,
    )
