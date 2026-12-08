"""Planned expenses (issue #167, design §5, F16): known future expenses with an exact amount and
an optional expected date. Which ones are close is computed here, not in the UI."""

from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from lodestar.domain.errors import FieldError
from lodestar.domain.money import quantize

PlannedStatus = Literal["planned", "done", "cancelled"]
STATUSES: tuple[PlannedStatus, ...] = ("planned", "done", "cancelled")
DUE_WITHIN = timedelta(days=60)


@dataclass(frozen=True)
class PlannedSpec:
    name: str
    amount: Decimal
    expected_date: date | None
    note: str | None


def validate(spec: PlannedSpec) -> PlannedSpec:
    """The spec trimmed, or a FieldError for the first invalid field, in form order."""
    name = spec.name.strip()
    if not name:
        raise FieldError("error.required", "name", "name: required")
    if spec.amount <= 0 or quantize(spec.amount) != spec.amount:
        raise FieldError("error.invalidAmount", "amount", "amount: euros, 2 decimals at most")
    note = (spec.note or "").strip() or None
    return replace(spec, name=name, note=note)


def due_soon(expected: date | None, status: PlannedStatus, today: date) -> bool:
    """Still planned and dated within 60 days, or already past its date."""
    return status == "planned" and expected is not None and expected <= today + DUE_WITHIN


def sort_key(status: PlannedStatus, expected: date | None) -> tuple[int, int, date]:
    """Planned first by date, the undated after them, then done, then cancelled."""
    return (STATUSES.index(status), expected is None, expected or date.max)
