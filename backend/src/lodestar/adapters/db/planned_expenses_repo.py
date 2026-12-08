"""Planned expenses in SQLite (issue #167, design §5): amounts as integer cents."""

from dataclasses import dataclass

from sqlalchemy import Engine
from sqlmodel import Session, func, select

from lodestar.adapters.db.tables import PlannedExpense
from lodestar.domain.errors import NotFound
from lodestar.domain.money import from_cents, to_cents
from lodestar.domain.planned import PlannedSpec, PlannedStatus, sort_key


@dataclass(frozen=True)
class StoredPlanned:
    id: int
    spec: PlannedSpec
    status: PlannedStatus


def _stored(row: PlannedExpense) -> StoredPlanned:
    assert row.id is not None
    spec = PlannedSpec(row.name, from_cents(row.amount_cents), row.expected_date, row.note)
    return StoredPlanned(row.id, spec, row.status)  # type: ignore[arg-type]


def _fill(row: PlannedExpense, spec: PlannedSpec) -> None:
    row.name = spec.name
    row.amount_cents = to_cents(spec.amount)
    row.expected_date = spec.expected_date
    row.note = spec.note


class PlannedExpenseRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def all(self) -> list[StoredPlanned]:
        """Planned first by date, the undated after them, then done, then cancelled."""
        with Session(self._engine) as session:
            rows = [_stored(r) for r in session.exec(select(PlannedExpense)).all()]
        return sorted(rows, key=lambda r: (*sort_key(r.status, r.spec.expected_date), r.id))

    def count(self) -> int:
        with Session(self._engine) as session:
            return session.exec(select(func.count()).select_from(PlannedExpense)).one()

    def add(self, spec: PlannedSpec, status: PlannedStatus = "planned") -> StoredPlanned:
        with Session(self._engine) as session:
            row = PlannedExpense(name="", amount_cents=1, status=status)
            _fill(row, spec)
            session.add(row)
            session.commit()
            session.refresh(row)
            return _stored(row)

    def _change(self, expense_id: int, spec: PlannedSpec | None,
                status: PlannedStatus | None) -> StoredPlanned:  # fmt: skip
        with Session(self._engine) as session:
            row = session.get(PlannedExpense, expense_id)
            if row is None:
                raise NotFound(f"planned expense {expense_id} not found")
            if spec is not None:
                _fill(row, spec)
            if status is not None:
                row.status = status
            session.add(row)
            session.commit()
            session.refresh(row)
            return _stored(row)

    def update(self, expense_id: int, spec: PlannedSpec) -> StoredPlanned:
        return self._change(expense_id, spec, None)

    def set_status(self, expense_id: int, status: PlannedStatus) -> StoredPlanned:
        return self._change(expense_id, None, status)
