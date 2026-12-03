"""Bank imports in SQLite: the statement's report and one draft per movement (issue #134)."""

import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime

from sqlalchemy import Engine
from sqlmodel import Session

from lodestar.adapters.db.drafts_repo import dump_lines
from lodestar.adapters.db.tables import BankImport, Draft, DraftVersion
from lodestar.domain.bank_formats import ColumnMap, Skipped, Statement

SOURCE = "bank_xlsx"


@dataclass(frozen=True)
class StoredImport:
    id: int
    account: str
    format: ColumnMap
    file_name: str
    created_at: datetime
    rows_read: int
    drafts_created: int
    skipped: list[Skipped]


class BankImportRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def record(
        self, account: str, fmt: ColumnMap, file_name: str, statement: Statement
    ) -> StoredImport:
        """The import and one pending draft per movement, in one transaction: all or nothing.
        Each draft keeps the bank's details as its origin; its line waits for a category."""
        now = datetime.now(UTC)
        rows_read = len(statement.lines) + len(statement.skipped)
        with Session(self._engine) as session:
            batch = BankImport(
                account=account,
                format=fmt.name,
                file_name=file_name,
                created_at=now,
                rows_read=rows_read,
                skipped=json.dumps([asdict(s) for s in statement.skipped]),
            )
            session.add(batch)
            session.flush()
            assert batch.id is not None
            for bank_line in statement.lines:
                draft = Draft(
                    source=SOURCE,
                    origin_text=bank_line.details or bank_line.note,
                    bank_import_id=batch.id,
                    created_at=now,
                )
                session.add(draft)
                session.flush()
                assert draft.id is not None
                session.add(
                    DraftVersion(
                        draft_id=draft.id,
                        version=1,
                        lines=dump_lines([bank_line.to_line()]),
                        author="ai",  # read by code, not typed by the user
                        created_at=now,
                    )
                )
            session.commit()
            return StoredImport(
                id=batch.id,
                account=account,
                format=fmt,
                file_name=file_name,
                created_at=now,
                rows_read=rows_read,
                drafts_created=len(statement.lines),
                skipped=list(statement.skipped),
            )
