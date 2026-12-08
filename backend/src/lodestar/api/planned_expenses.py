"""Piano's planned expenses (issue #167, design §5, §8, F16): list, add, edit, set status.

No delete: an expense that won't happen is cancelled, so its history stays.
"""

import datetime as dt
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from lodestar.adapters.db.planned_expenses_repo import PlannedExpenseRepository, StoredPlanned
from lodestar.api.instruments import Today
from lodestar.domain.planned import PlannedSpec, PlannedStatus, due_soon, validate

router = APIRouter(prefix="/api/planned-expenses", tags=["planned-expenses"])


def get_planned(request: Request) -> PlannedExpenseRepository:
    return PlannedExpenseRepository(request.app.state.engine)


Planned = Annotated[PlannedExpenseRepository, Depends(get_planned)]


class PlannedIn(BaseModel):
    name: str
    amount: Decimal  # euros, 2 decimals at most, positive
    expected_date: dt.date | None = None
    note: str | None = None


class StatusIn(BaseModel):
    status: PlannedStatus


class PlannedOut(BaseModel):
    id: int
    name: str
    amount: Decimal
    expected_date: dt.date | None
    status: PlannedStatus
    note: str | None
    due_soon: bool  # still planned and dated within 60 days, or overdue


def _spec(body: PlannedIn) -> PlannedSpec:
    return validate(PlannedSpec(body.name, body.amount, body.expected_date, body.note))


def _out(stored: StoredPlanned, today: dt.date) -> PlannedOut:
    spec = stored.spec
    return PlannedOut(
        id=stored.id,
        name=spec.name,
        amount=spec.amount,
        expected_date=spec.expected_date,
        status=stored.status,
        note=spec.note,
        due_soon=due_soon(spec.expected_date, stored.status, today),
    )


@router.get("")
def list_planned(planned: Planned, today: Today) -> list[PlannedOut]:
    """Planned first by date, the undated after them, then done, then cancelled."""
    return [_out(p, today) for p in planned.all()]


@router.post("", status_code=201)
def create_planned(body: PlannedIn, planned: Planned, today: Today) -> PlannedOut:
    return _out(planned.add(_spec(body)), today)


@router.put("/{expense_id}")
def update_planned(expense_id: int, body: PlannedIn, planned: Planned, today: Today) -> PlannedOut:
    return _out(planned.update(expense_id, _spec(body)), today)


@router.patch("/{expense_id}/status")
def set_planned_status(
    expense_id: int, body: StatusIn, planned: Planned, today: Today
) -> PlannedOut:
    return _out(planned.set_status(expense_id, body.status), today)
