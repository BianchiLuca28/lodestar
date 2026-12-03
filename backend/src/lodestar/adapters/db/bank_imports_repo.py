"""Bank imports in SQLite: the statement's report and one draft per movement (issue #134)."""

import json
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime

from sqlalchemy import Engine, and_, or_
from sqlmodel import Session, col, select

from lodestar.adapters.db.drafts_repo import dump_lines, load_lines
from lodestar.adapters.db.tables import BankImport, Draft, DraftVersion, Transaction
from lodestar.domain.bank_formats import BankLine, ColumnMap, Known, Skipped
from lodestar.domain.drafts import DUPLICATE_WINDOW
from lodestar.domain.money import from_cents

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
    to_check: int  # drafts near a ledger line: the Inbox flags them "possibile duplicato"
    skipped: list[Skipped]


class BankImportRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def known(self, account: str, first: date, last: date) -> tuple[list[Known], list[Known]]:
        """What is already recorded for `account` around [first, last] (issue #135): its ledger
        lines, and the lines of the drafts that count as seen: every pending draft, whatever its
        source, and the rejected drafts of earlier bank imports (the user said no once)."""
        start, end = first - DUPLICATE_WINDOW, last + DUPLICATE_WINDOW
        with Session(self._engine) as session:
            rows = session.exec(
                select(Transaction).where(
                    col(Transaction.date) >= start,
                    col(Transaction.date) <= end,
                    or_(
                        col(Transaction.from_account) == account,
                        col(Transaction.to_account) == account,
                    ),
                )
            ).all()
            drafts = session.exec(
                select(Draft, DraftVersion)
                .join(
                    DraftVersion,
                    and_(
                        col(DraftVersion.draft_id) == col(Draft.id),
                        col(DraftVersion.version) == col(Draft.version),
                    ),
                )
                .where(
                    or_(
                        col(Draft.status) == "pending",
                        and_(col(Draft.status) == "rejected", col(Draft.source) == SOURCE),
                    )
                )
            ).all()
        ledger = [
            Known(r.id, r.date, from_cents(r.amount_cents), r.from_account, r.to_account)
            for r in rows
            if r.id is not None
        ]
        inbox = [
            Known(draft.id, line.date, line.amount, line.from_account, line.to_account)
            for draft, version in drafts
            if draft.id is not None
            for line in load_lines(version.lines)
            if start <= line.date <= end and account in (line.from_account, line.to_account)
        ]
        return ledger, inbox

    def record(
        self,
        account: str,
        fmt: ColumnMap,
        file_name: str,
        lines: list[BankLine],
        skipped: list[Skipped],
        to_check: int = 0,
    ) -> StoredImport:
        """The import and one pending draft per movement, in one transaction: all or nothing.
        Each draft keeps the bank's details as its origin; its line waits for a category."""
        now = datetime.now(UTC)
        rows_read = len(lines) + len(skipped)
        with Session(self._engine) as session:
            batch = BankImport(
                account=account,
                format=fmt.name,
                file_name=file_name,
                created_at=now,
                rows_read=rows_read,
                skipped=json.dumps([asdict(s) for s in skipped]),
            )
            session.add(batch)
            session.flush()
            assert batch.id is not None
            for bank_line in lines:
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
                drafts_created=len(lines),
                to_check=to_check,
                skipped=list(skipped),
            )
