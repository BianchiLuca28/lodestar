"""The bank formats the user mapped, in SQLite (issue #144): each one a column map, read by the
same code as the built-in ones (ADR 0024)."""

import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime

from sqlalchemy import Engine
from sqlmodel import Session, col, select

from lodestar.adapters.db.tables import BankFormat
from lodestar.domain.bank_formats import ColumnMap, Columns, saved_map
from lodestar.domain.errors import NotFound

PREFIX = "saved-"  # a saved map's name, as imports store it: "saved-3"


@dataclass(frozen=True)
class SavedFormat:
    id: int
    label: str
    header: tuple[str, ...]
    columns: Columns
    created_at: datetime

    @property
    def map(self) -> ColumnMap:
        return saved_map(f"{PREFIX}{self.id}", self.label, self.header, self.columns)


def _load(row: BankFormat) -> SavedFormat:
    assert row.id is not None
    raw = json.loads(row.columns)
    columns = Columns(**(raw | {"skip": tuple(raw.get("skip", ()))}))
    return SavedFormat(row.id, row.label, tuple(json.loads(row.header)), columns, row.created_at)


class BankFormatRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def all(self) -> list[SavedFormat]:
        """Every saved format, oldest first: the order in which they are recognised."""
        with Session(self._engine) as session:
            rows = session.exec(select(BankFormat).order_by(col(BankFormat.id))).all()
        return [_load(r) for r in rows]

    def add(self, label: str, header: tuple[str, ...], columns: Columns) -> SavedFormat:
        with Session(self._engine) as session:
            row = BankFormat(
                label=label,
                header=json.dumps(list(header), ensure_ascii=False),
                columns=json.dumps(asdict(columns), ensure_ascii=False),
                created_at=datetime.now(UTC),
            )
            session.add(row)
            session.commit()
            session.refresh(row)
            return _load(row)

    def rename(self, format_id: int, label: str) -> SavedFormat:
        with Session(self._engine) as session:
            row = session.get(BankFormat, format_id)
            if row is None:
                raise NotFound(f"bank format {format_id} not found")
            row.label = label
            session.add(row)
            session.commit()
            session.refresh(row)
            return _load(row)

    def delete(self, format_id: int) -> None:
        """Imports made with it keep their drafts and report."""
        with Session(self._engine) as session:
            row = session.get(BankFormat, format_id)
            if row is None:
                raise NotFound(f"bank format {format_id} not found")
            session.delete(row)
            session.commit()
