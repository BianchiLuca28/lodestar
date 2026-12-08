"""Planned expenses (issue #167, design §5, F16): exact amounts, an optional date, and which
ones are close enough to highlight."""

from datetime import date
from decimal import Decimal

import pytest

from lodestar.domain.errors import FieldError
from lodestar.domain.planned import PlannedSpec, due_soon, sort_key, validate

TODAY = date(2026, 12, 8)


@pytest.mark.parametrize(
    ("expected", "status", "soon"),
    [
        (date(2027, 2, 6), "planned", True),  # exactly 60 days
        (date(2027, 2, 7), "planned", False),  # 61 days
        (date(2026, 12, 1), "planned", True),  # overdue, still planned
        (None, "planned", False),  # no date yet
        (date(2026, 12, 20), "done", False),
        (date(2026, 12, 20), "cancelled", False),
    ],
)
def test_a_planned_expense_within_60_days_or_overdue_is_due_soon(
    expected: date | None, status: str, soon: bool
) -> None:
    assert due_soon(expected, status, TODAY) is soon  # type: ignore[arg-type]


def spec(**change: object) -> PlannedSpec:
    base: dict[str, object] = {"name": "Auto", "amount": Decimal("10000.00"),
                               "expected_date": None, "note": None}  # fmt: skip
    return PlannedSpec(**(base | change))  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("change", "field"),
    [({"name": "  "}, "name"), ({"amount": Decimal("0")}, "amount"),
     ({"amount": Decimal("-5")}, "amount"), ({"amount": Decimal("1.005")}, "amount")],
)  # fmt: skip
def test_a_planned_expense_needs_a_name_and_a_positive_amount_in_cents(
    change: dict[str, object], field: str
) -> None:
    with pytest.raises(FieldError) as error:
        validate(spec(**change))
    assert error.value.field == field


def test_valid_specs_are_trimmed() -> None:
    assert validate(spec(name=" Telefono ", note="  ")) == spec(name="Telefono", note=None)


def test_planned_come_first_by_date_then_undated_then_done_and_cancelled() -> None:
    rows = [
        ("done", date(2026, 1, 1)), ("planned", None), ("cancelled", None),
        ("planned", date(2027, 5, 1)), ("planned", date(2027, 1, 1)),
    ]  # fmt: skip
    ordered = sorted(rows, key=lambda r: sort_key(r[0], r[1]))  # type: ignore[arg-type]
    assert ordered == [
        ("planned", date(2027, 1, 1)), ("planned", date(2027, 5, 1)), ("planned", None),
        ("done", date(2026, 1, 1)), ("cancelled", None),
    ]  # fmt: skip
