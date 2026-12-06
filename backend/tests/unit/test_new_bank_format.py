"""A bank Lodestar doesn't know gets its column map from the user, once (issue #144, ADR 0024):
the user's columns become a ColumnMap, read by the same code as the built-in maps."""

import datetime as dt
from decimal import Decimal

import pytest

from lodestar.domain.bank_formats import (
    FINECO,
    FORMATS,
    INTESA,
    Columns,
    column_problems,
    fits,
    header_of,
    mapping_problem,
    read_statement,
    recognise,
    saved_map,
)

ACCOUNT = "Banca Aurora"
HEADER = ("Date", "Description", "Amount", "Currency", "State")


def third(*rows: tuple[object, ...]) -> list[tuple[object, ...]]:
    """A third layout: two preamble rows, ISO dates as text, amounts as text with a point."""
    return [("Account statement",), ("Generated 2026-11-20",), (), HEADER, *rows]


ROWS = third(
    ("2026-11-18 14:02:11", "Coffee Lab", "-3.20", "EUR", "COMPLETED"),
    ("2026-11-17", "Top-up", "1,250.00", "EUR", "COMPLETED"),
    ("2026-11-16 09:00:00", "Bookshop", "-12.50", "EUR", "PENDING"),
)
COLUMNS = Columns(date="Date", note="Description", amount="Amount", status="State",
                  skip=("PENDING",), date_format="ymd", decimal=".")  # fmt: skip


def test_the_user_s_columns_become_a_map_read_like_the_built_in_ones() -> None:
    fmt = saved_map("saved-1", "Revolut", HEADER, COLUMNS)
    statement = read_statement(ROWS, fmt, ACCOUNT)
    out, top_up = statement.lines
    assert (out.day, out.amount, out.from_account, out.note) == (
        dt.date(2026, 11, 18), Decimal("3.20"), ACCOUNT, "Coffee Lab"
    )  # fmt: skip
    assert (top_up.amount, top_up.to_account) == (Decimal("1250.00"), ACCOUNT)
    assert [(s.row, s.reason) for s in statement.skipped] == [(7, "notBooked")]


def test_a_saved_map_is_recognised_by_its_header_after_the_built_in_ones() -> None:
    fmt = saved_map("saved-1", "Revolut", HEADER, COLUMNS)
    assert recognise(ROWS, (*FORMATS, fmt)) == fmt
    assert recognise(ROWS) is None
    assert header_of(ROWS) == HEADER


@pytest.mark.parametrize(
    ("text", "date_format", "day"),
    [
        ("03/11/2026", "dmy", dt.date(2026, 11, 3)),
        ("03.11.2026", "dmy", dt.date(2026, 11, 3)),
        ("11/03/2026", "mdy", dt.date(2026, 11, 3)),
        ("2026-11-03", "ymd", dt.date(2026, 11, 3)),
        ("2026-11-03T10:15:00", "ymd", dt.date(2026, 11, 3)),
        ("03/11/2026 10:15", "dmy", dt.date(2026, 11, 3)),
        ("2026-11-03", "dmy", None),  # not the format the user confirmed
        ("31/02/2026", "dmy", None),
    ],
)
def test_text_dates_follow_the_confirmed_format(
    text: str, date_format: str, day: dt.date | None
) -> None:
    columns = Columns(date="Date", note="Description", amount="Amount", date_format=date_format,
                      decimal=".")  # fmt: skip
    statement = read_statement(third((text, "x", "-1.00", "EUR", "")), saved_map(
        "s", "S", HEADER, columns), ACCOUNT)  # fmt: skip
    assert [line.day for line in statement.lines] == ([day] if day else [])


@pytest.mark.parametrize(
    ("text", "decimal", "amount"),
    [
        ("-1.234,56", ",", Decimal("1234.56")),
        ("-1,234.56", ".", Decimal("1234.56")),
        ("-12.5", ".", Decimal("12.50")),
        ("-12,50", ".", None),  # read as 1250 would be wrong: a comma is a thousands mark
        ("-12.505", ".", None),
    ],
)
def test_text_amounts_follow_the_confirmed_number_format(
    text: str, decimal: str, amount: Decimal | None
) -> None:
    columns = Columns(date="Date", note="Description", amount="Amount", date_format="ymd",
                      decimal=decimal)  # fmt: skip
    rows = third(("2026-11-03", "x", text, "EUR", ""))
    statement = read_statement(rows, saved_map("s", "S", HEADER, columns), ACCOUNT)
    assert [line.amount for line in statement.lines] == ([amount] if amount else [])


def test_the_built_in_maps_keep_reading_italian_dates_and_numbers() -> None:
    assert (INTESA.date_format, INTESA.decimal) == ("dmy", ",")
    assert (FINECO.date_format, FINECO.decimal) == ("dmy", ",")


def test_columns_must_be_in_the_file_and_the_amount_one_way_only() -> None:
    assert column_problems(COLUMNS, HEADER) == []
    assert column_problems(Columns(date="Data", note="Description", amount="Amount"), HEADER) == [
        "date: 'Data' is not a column of the file"
    ]
    assert column_problems(Columns(date="Date", note="Description"), HEADER) == [
        "amount: choose one signed amount column, or both a money-in and a money-out column"
    ]
    both = Columns(date="Date", note="Description", amount="Amount", money_in="Amount",
                   money_out="Currency")  # fmt: skip
    assert "amount: one signed column or money in and out, not both" in column_problems(
        both, HEADER
    )
    twice = Columns(date="Date", note="Description", money_in="Amount", money_out="Amount")
    assert column_problems(twice, HEADER) == ["amount: money in and money out are one column"]
    assert column_problems(Columns(date="Amount", note="Description", amount="Amount"),
                           HEADER) == ["date: the same column as the amount"]  # fmt: skip
    no_status = Columns(date="Date", note="Description", amount="Amount", skip=("PENDING",))
    assert column_problems(no_status, HEADER) == ["skip: values to skip need a status column"]
    odd = Columns(date="Date", note="Description", amount="Amount", date_format="ydm",
                  decimal=";")  # fmt: skip
    assert column_problems(odd, HEADER) == [
        "date_format: one of dmy, mdy, ymd",
        "decimal: ',' or '.'",
    ]


def test_a_chosen_map_fits_a_header_that_has_its_columns() -> None:
    fmt = saved_map("saved-1", "Revolut", HEADER, COLUMNS)
    assert fits(fmt, (*HEADER, "Balance"))  # the bank added a column
    assert not fits(fmt, ("Date", "Description", "Currency", "State"))
    assert fits(INTESA, INTESA.header)


def test_a_wrong_mapping_is_refused_with_its_reason() -> None:
    text_as_amount = Columns(date="Date", note="Amount", amount="Description",
                             date_format="ymd", decimal=".")  # fmt: skip
    statement = read_statement(ROWS, saved_map("s", "S", HEADER, text_as_amount), ACCOUNT)
    assert mapping_problem(statement) == "error.mapBadAmounts"

    wrong_dates = Columns(date="Date", note="Description", amount="Amount", decimal=".")
    statement = read_statement(ROWS, saved_map("s", "S", HEADER, wrong_dates), ACCOUNT)
    assert mapping_problem(statement) == "error.mapBadDates"

    good = read_statement(ROWS, saved_map("s", "S", HEADER, COLUMNS), ACCOUNT)
    assert mapping_problem(good) is None
    assert mapping_problem(read_statement(third(), saved_map("s", "S", HEADER, COLUMNS),
                                          ACCOUNT)) == "error.mapReadsNothing"  # fmt: skip
