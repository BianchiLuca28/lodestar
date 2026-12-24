"""Drafts and their versions in SQLite. Approval writes the ledger in the same transaction."""

import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Engine, or_, update
from sqlmodel import Session, col, select

from lodestar.adapters.db.tables import Draft, DraftVersion, InboundMessage, Transaction
from lodestar.adapters.db.transactions_repo import new_row
from lodestar.domain.bank_formats import Proposal
from lodestar.domain.drafts import DUPLICATE_WINDOW, Existing, ensure_pending
from lodestar.domain.errors import Conflict, NotFound
from lodestar.domain.ledger import Catalog, LineInput, validate_line
from lodestar.domain.money import from_cents

CHAT_SOURCES = ("telegram", "receipt")  # drafts sent back to the chat with ✅/❌ (#141)
QUEUED = "queued"  # drafts.suggestion: the model has yet to suggest a category (#137)


def dump_lines(lines: Sequence[LineInput]) -> str:
    def row(line: LineInput) -> dict[str, Any]:
        return asdict(line) | {"date": line.date.isoformat(), "amount": str(line.amount)}

    return json.dumps([row(line) for line in lines], ensure_ascii=False)


def load_lines(text: str) -> list[LineInput]:
    return [
        LineInput(**(d | {"date": date.fromisoformat(d["date"]), "amount": Decimal(d["amount"])}))
        for d in json.loads(text)
    ]


def dump_proposal(proposal: Proposal | None) -> str | None:
    if proposal is None:
        return None
    return json.dumps(
        {k: str(v) if isinstance(v, Decimal) else v for k, v in asdict(proposal).items()}
    )


def load_proposal(text: str | None) -> Proposal | None:
    if text is None:
        return None
    d = json.loads(text)
    money = {k: Decimal(d[k]) if d[k] is not None else None for k in ("quantity", "price")}
    return Proposal(**(d | money))


@dataclass(frozen=True)
class StoredVersion:
    version: int
    lines: list[LineInput]
    author: str
    created_at: datetime
    telegram_message_id: int | None = None


@dataclass(frozen=True)
class StoredDraft:
    draft: Draft
    lines: list[LineInput]  # the current version
    versions: list[StoredVersion]


def claim(session: Session, draft: Draft) -> None:
    """Take the database's write lock for a draft that is still pending, or raise Conflict.

    Reading "pending" is not enough: two callers (the Inbox and a Telegram ✅) can both read it
    before either writes, and both write the ledger (#251). This UPDATE takes SQLite's write lock
    at once, so the second caller waits until the first commits, then finds the draft decided.
    """
    claimed = session.execute(
        update(Draft)
        .where(col(Draft.id) == draft.id, col(Draft.status) == "pending")
        .values(status="pending")
    )
    if claimed.rowcount == 0:  # type: ignore[attr-defined]
        session.refresh(draft)
        ensure_pending(draft.status)
    session.refresh(draft)  # another caller may have added a version meanwhile


class MessageAlreadyHandled(Exception):
    """The Telegram message a change came from was handled meanwhile: /annulla pressed while the
    model was reading it, now that the two run in separate jobs (#262). Nothing is saved."""


def _handled(session: Session, message_id: int | None, when: datetime) -> None:
    """Mark the Telegram message a change came from as handled, in the change's transaction: an
    app stopped right after the change never makes it again (#253), and a message cancelled
    while it was read makes nothing (#262)."""
    if message_id is None:
        return
    message = session.get(InboundMessage, message_id)
    if message is None:
        return
    if message.processed_at is not None:
        raise MessageAlreadyHandled(f"message {message_id} was handled meanwhile")
    message.processed_at = when
    session.add(message)


class DraftRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    @staticmethod
    def _versions(session: Session, draft_id: int) -> list[StoredVersion]:
        rows = session.exec(
            select(DraftVersion)
            .where(DraftVersion.draft_id == draft_id)
            .order_by(col(DraftVersion.version))
        ).all()
        return [
            StoredVersion(
                r.version, load_lines(r.lines), r.author, r.created_at, r.telegram_message_id
            )
            for r in rows
        ]

    def _stored(self, session: Session, draft: Draft) -> StoredDraft:
        assert draft.id is not None
        versions = self._versions(session, draft.id)
        return StoredDraft(draft, versions[-1].lines, versions)

    @staticmethod
    def _pending(session: Session, draft_id: int) -> Draft:
        """The draft, still pending, claimed for this transaction (see `claim`)."""
        draft = session.get(Draft, draft_id)
        if draft is None:
            raise NotFound(f"draft {draft_id} not found")
        ensure_pending(draft.status)
        claim(session, draft)
        return draft

    def _save(self, session: Session, draft: Draft) -> StoredDraft:
        session.add(draft)
        session.commit()
        session.refresh(draft)
        return self._stored(session, draft)

    def create(
        self,
        lines: Sequence[LineInput],
        source: str,
        origin_text: str | None,
        author: str = "ai",
        confidence: float | None = None,
        review_note: str | None = None,
        inbound_message_id: int | None = None,
        photo_file: str | None = None,
        photo_text: str | None = None,
    ) -> StoredDraft:
        now = datetime.now(UTC)
        with Session(self._engine) as session:
            _handled(session, inbound_message_id, now)  # first: a cancelled message makes nothing
            draft = Draft(
                source=source,
                origin_text=origin_text,
                confidence=confidence,
                review_note=review_note,
                inbound_message_id=inbound_message_id,
                photo_file=photo_file,
                photo_text=photo_text,
                created_at=now,
            )
            session.add(draft)
            session.flush()
            assert draft.id is not None
            session.add(
                DraftVersion(
                    draft_id=draft.id,
                    version=1,
                    lines=dump_lines(lines),
                    author=author,
                    created_at=now,
                )
            )
            return self._save(session, draft)

    def get(self, draft_id: int) -> StoredDraft:
        with Session(self._engine) as session:
            draft = session.get(Draft, draft_id)
            if draft is None:
                raise NotFound(f"draft {draft_id} not found")
            return self._stored(session, draft)

    def by_inbound_message(self, message_id: int) -> StoredDraft | None:
        """The draft made from a Telegram message, if any (one at most, #253)."""
        with Session(self._engine) as session:
            draft = session.exec(
                select(Draft).where(Draft.inbound_message_id == message_id)
            ).first()
            return self._stored(session, draft) if draft else None

    def by_photo(self, names: Sequence[str]) -> list[StoredDraft]:
        """The drafts that show one of these photo files, newest first (#257)."""
        query = (
            select(Draft)
            .where(col(Draft.photo_file).in_(list(names)))
            .order_by(col(Draft.id).desc())
        )
        with Session(self._engine) as session:
            return [self._stored(session, d) for d in session.exec(query).all()]

    def photo_files(self) -> set[str]:
        """Every photo file a draft points to."""
        with Session(self._engine) as session:
            query = select(Draft.photo_file).where(col(Draft.photo_file).is_not(None))
            return {name for name in session.exec(query).all() if name}

    def by_status(self, status: str | None) -> list[StoredDraft]:
        query = select(Draft).order_by(col(Draft.created_at).desc(), col(Draft.id).desc())
        if status:
            query = query.where(Draft.status == status)
        with Session(self._engine) as session:
            return [self._stored(session, d) for d in session.exec(query).all()]

    def add_version(
        self,
        draft_id: int,
        lines: Sequence[LineInput],
        author: str,
        review_note: str | None = None,
        resend: bool = False,
        handled_message_id: int | None = None,
        origin_text: str | None = None,
    ) -> StoredDraft:
        """A new current version. The API validates its lines first, so no review note there;
        a Telegram correction may carry one, and `resend` sends it back with ✅/❌.
        `handled_message_id`: the reply it came from, marked handled in the same transaction.
        `origin_text`: the message as the user edited it (#254), the base of later corrections."""
        with Session(self._engine) as session:
            draft = self._pending(session, draft_id)
            draft.version += 1
            draft.review_note = review_note
            if author == "user":
                draft.suggestion = None  # the user's choice wins over a suggestion to come
            if resend:
                draft.telegram_sent_at = None
            if origin_text is not None:
                draft.origin_text = origin_text
            session.add(
                DraftVersion(
                    draft_id=draft_id,
                    version=draft.version,
                    lines=dump_lines(lines),
                    author=author,
                    created_at=datetime.now(UTC),
                )
            )
            _handled(session, handled_message_id, datetime.now(UTC))
            return self._save(session, draft)

    def approve(self, draft_id: int, catalog: Catalog) -> StoredDraft:
        """Write the current lines to the ledger and mark the draft approved: all or nothing.

        The one approval path for the Inbox and Telegram. Parser output may be invalid (a review
        note), so every line is validated first: nothing invalid reaches the ledger.
        """
        with Session(self._engine) as session:
            draft = self._pending(session, draft_id)
            if draft.proposal is not None:
                raise Conflict("error.useTradeForm", "a trade proposal is recorded as a trade")
            lines = self._versions(session, draft_id)[-1].lines
            for line in lines:
                validate_line(line, catalog)
            session.add_all([new_row(line, draft.source) for line in lines])
            draft.status, draft.decided_at = "approved", datetime.now(UTC)
            draft.suggestion = None
            return self._save(session, draft)

    def reject(self, draft_id: int, handled_message_id: int | None = None) -> StoredDraft:
        """`handled_message_id`: the /annulla that rejects it, marked handled with it (#253)."""
        with Session(self._engine) as session:
            draft = self._pending(session, draft_id)
            draft.status, draft.decided_at = "rejected", datetime.now(UTC)
            draft.suggestion = None
            _handled(session, handled_message_id, datetime.now(UTC))
            return self._save(session, draft)

    def queued(self) -> list[StoredDraft]:
        """Pending drafts waiting for a category suggestion, in import order (#137)."""
        query = (
            select(Draft)
            .where(Draft.status == "pending", Draft.suggestion == QUEUED)
            .order_by(col(Draft.id))
        )
        with Session(self._engine) as session:
            return [self._stored(session, d) for d in session.exec(query).all()]

    def apply_suggestion(
        self,
        draft_id: int,
        seen_version: int,
        category: str,
        subcategory: str | None,
        review_note: str | None,
    ) -> bool:
        """The suggestion, as a new AI version of the lines still without a category, and the
        draft leaves the queue. Only for a draft still pending, still queued and still at the
        version the model saw: a user's edit or decision meanwhile wins."""
        with Session(self._engine) as session:
            draft = session.get(Draft, draft_id)
            if draft is None or draft.status != "pending" or draft.suggestion != QUEUED:
                return False
            draft.suggestion = None
            if draft.version != seen_version:
                session.add(draft)
                session.commit()
                return False
            draft.review_note = review_note
            if category:
                lines = [
                    replace(line, category=category, subcategory=subcategory)
                    if not line.category
                    else line
                    for line in self._versions(session, draft_id)[-1].lines
                ]
                draft.version += 1
                session.add(
                    DraftVersion(
                        draft_id=draft_id,
                        version=draft.version,
                        lines=dump_lines(lines),
                        author="ai",
                        created_at=datetime.now(UTC),
                    )
                )
            session.add(draft)
            session.commit()
            return True

    def wait_for_model(self, draft_ids: Sequence[int], note: str) -> None:
        """The model did not answer: these drafts stay queued, and say why they wait."""
        with Session(self._engine) as session:
            for draft in session.exec(select(Draft).where(col(Draft.id).in_(draft_ids))).all():
                if draft.status == "pending" and draft.suggestion == QUEUED:
                    draft.review_note = note
                    session.add(draft)
            session.commit()

    def unsent_telegram(self) -> list[StoredDraft]:
        """Pending chat drafts (texts, receipt photos) not yet sent with buttons, oldest first.
        A receipt uploaded in the Inbox (#142) has no Telegram message and stays out of the chat."""
        from_chat = or_(col(Draft.source) == "telegram", col(Draft.inbound_message_id).is_not(None))
        query = (
            select(Draft)
            .where(Draft.status == "pending", col(Draft.source).in_(CHAT_SOURCES), from_chat)
            .where(col(Draft.telegram_sent_at).is_(None))
            .order_by(col(Draft.id))
        )
        with Session(self._engine) as session:
            return [self._stored(session, d) for d in session.exec(query).all()]

    def send_refused(self, draft_id: int, when: datetime, give_up_after: int) -> bool:
        """Count a send Telegram refused; after `give_up_after` the draft stays in the Inbox
        only: marked sent, with no message (#252). True when it was given up."""
        with Session(self._engine) as session:
            draft = session.get(Draft, draft_id)
            if draft is None:
                return False
            draft.telegram_attempts += 1
            given_up = draft.telegram_attempts >= give_up_after
            if given_up:
                draft.telegram_sent_at = when
            session.add(draft)
            session.commit()
            return given_up

    def mark_sent(self, draft_id: int, when: datetime, message_id: int | None = None) -> None:
        """The draft was sent; its current version remembers the message, for replies."""
        with Session(self._engine) as session:
            draft = session.get(Draft, draft_id)
            if draft is None:
                return
            draft.telegram_sent_at = when
            session.add(draft)
            if message_id is not None:
                current = session.exec(
                    select(DraftVersion).where(
                        DraftVersion.draft_id == draft_id, DraftVersion.version == draft.version
                    )
                ).one()
                current.telegram_message_id = message_id
                session.add(current)
            session.commit()

    def decided_unclosed(self) -> list[StoredDraft]:
        """Decided drafts whose Telegram message still shows ✅/❌ (decided in the Inbox)."""
        query = (
            select(Draft)
            .where(Draft.status != "pending", col(Draft.source).in_(CHAT_SOURCES))
            .where(col(Draft.telegram_sent_at).is_not(None))
            .where(col(Draft.telegram_closed_at).is_(None))
            .order_by(col(Draft.id))
        )
        with Session(self._engine) as session:
            return [self._stored(session, d) for d in session.exec(query).all()]

    def mark_closed(self, draft_id: int, when: datetime) -> None:
        """Its Telegram message now shows the outcome."""
        with Session(self._engine) as session:
            draft = session.get(Draft, draft_id)
            if draft is not None:
                draft.telegram_closed_at = when
                session.add(draft)
                session.commit()

    def by_telegram_message(self, message_id: int) -> StoredDraft | None:
        """The draft any of whose versions was sent in this Telegram message."""
        with Session(self._engine) as session:
            row = session.exec(
                select(DraftVersion).where(DraftVersion.telegram_message_id == message_id)
            ).first()
            draft = session.get(Draft, row.draft_id) if row else None
            return self._stored(session, draft) if draft else None

    def near(self, line: LineInput) -> list[Existing]:
        """Ledger lines sharing an account with `line` within the duplicate window."""
        accounts = [a for a in (line.from_account, line.to_account) if a]
        query = select(Transaction).where(
            Transaction.date >= line.date - DUPLICATE_WINDOW,
            Transaction.date <= line.date + DUPLICATE_WINDOW,
            or_(
                col(Transaction.from_account).in_(accounts),
                col(Transaction.to_account).in_(accounts),
            ),
        )
        with Session(self._engine) as session:
            rows = session.exec(query).all()
        return [
            Existing(r.id, r.date, from_cents(r.amount_cents), r.from_account, r.to_account)
            for r in rows
            if r.id is not None
        ]
