"""Bank imports in SQLite: the statement's report and one draft per movement (issue #134)."""

import json
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime

from sqlalchemy import Engine, and_, func, or_
from sqlmodel import Session, col, select

from lodestar.adapters.db.drafts_repo import QUEUED, dump_lines, dump_proposal, load_lines
from lodestar.adapters.db.tables import BankImport, Draft, DraftVersion, Transaction
from lodestar.domain.bank_formats import BankLine, ColumnMap, Known, Skipped
from lodestar.domain.drafts import DUPLICATE_WINDOW
from lodestar.domain.errors import NotFound
from lodestar.domain.money import from_cents

SOURCE = "bank_xlsx"


@dataclass(frozen=True)
class PendingImport:
    """An import that still has drafts to review (#136)."""

    id: int
    account: str
    format: str  # the format's name, e.g. "intesa"
    file_name: str
    created_at: datetime
    pending: int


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
        rows_read: int | None = None,
    ) -> StoredImport:
        """The import and one pending draft per movement, in one transaction: all or nothing.
        Each draft keeps the bank's details as its origin; a line without a category waits for
        the model's suggestion, and a broker's trade keeps its proposal (#139)."""
        now = datetime.now(UTC)
        if rows_read is None:  # one row per line, unless rows were merged (a coupon, #139)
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
                    # the model suggests its category in the background
                    suggestion=None if bank_line.category else QUEUED,
                    bank_category=bank_line.hint,
                    review_note=bank_line.review_note,
                    proposal=dump_proposal(bank_line.proposal),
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

    def with_pending(self) -> list[PendingImport]:
        """Imports that still have pending drafts, newest first."""
        pending = func.count(col(Draft.id))
        with Session(self._engine) as session:
            rows = session.exec(
                select(BankImport, pending)
                .join(Draft, col(Draft.bank_import_id) == col(BankImport.id))
                .where(col(Draft.status) == "pending")
                .group_by(col(BankImport.id))
                .order_by(col(BankImport.created_at).desc(), col(BankImport.id).desc())
            ).all()
        return [
            PendingImport(b.id, b.account, b.format, b.file_name, b.created_at, count)
            for b, count in rows
            if b.id is not None
        ]

    def pending_drafts(self, import_id: int) -> list[int]:
        """The ids of the import's pending drafts, in the statement's order; NotFound if the
        import doesn't exist."""
        with Session(self._engine) as session:
            if session.get(BankImport, import_id) is None:
                raise NotFound(f"bank import {import_id} not found")
            ids = session.exec(
                select(Draft.id)
                .where(col(Draft.bank_import_id) == import_id, col(Draft.status) == "pending")
                .order_by(col(Draft.id))
            ).all()
        return [i for i in ids if i is not None]
