"""Inbound Telegram messages and the last-poll time in SQLite."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Engine, func
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from lodestar.adapters.db.tables import AppState, InboundMessage
from lodestar.adapters.telegram import ParsedUpdate
from lodestar.domain.errors import Conflict, NotFound

LAST_POLL = "telegram.last_poll_at"
LAST_UPDATE = "telegram.last_update_id"
# The relay (#243): the last successful read, and the last failure (cleared by a success).
RELAY_LAST_READ = "relay.last_read_at"
RELAY_ERROR = "relay.error"
DOWNLOAD_TRIES = "telegram.download_tries."  # + the update id (#252)
# How many times a message is tried before it is given up (#252).
MAX_ATTEMPTS = 3


def _utc(value: datetime) -> datetime:
    # SQLite drops the timezone; every stored datetime is UTC.
    return value if value.tzinfo else value.replace(tzinfo=UTC)


class InboundRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def _get(self, key: str) -> str | None:
        with Session(self._engine) as session:
            row = session.get(AppState, key)
            return row.value if row else None

    def _set(self, key: str, value: str) -> None:
        with Session(self._engine) as session:
            row = session.get(AppState, key) or AppState(key=key, value=value)
            row.value = value
            session.add(row)
            session.commit()

    def next_offset(self) -> int | None:
        """The offset that confirms every update seen so far, stored or skipped."""
        seen = self._get(LAST_UPDATE)
        with Session(self._engine) as session:
            stored = session.exec(select(func.max(InboundMessage.telegram_update_id))).one()
        highest = max([int(v) for v in (seen, stored) if v is not None], default=None)
        return None if highest is None else highest + 1

    def mark_seen(self, update_id: int) -> None:
        current = self.next_offset()
        if current is None or update_id >= current:
            self._set(LAST_UPDATE, str(update_id))

    def add(
        self,
        update: ParsedUpdate,
        raw: dict[str, Any],
        now: datetime,
        file_path: str | None = None,
        processed_at: datetime | None = None,
    ) -> bool:
        """Store one update, with the photo kept for it; False when it was already stored.
        `processed_at`: already handled (a photo Telegram no longer has, #243)."""
        row = InboundMessage(
            telegram_update_id=update.update_id,
            kind=update.kind,
            chat_id=update.chat_id,
            message_id=update.message_id,
            text=update.text,
            file_id=update.file_id,
            file_path=file_path,
            sent_at=update.sent_at,
            received_at=now,
            processed_at=processed_at,
            raw=json.dumps(raw, ensure_ascii=False),
            edited=update.edited,
            media=update.media,
        )
        with Session(self._engine) as session:
            session.add(row)
            try:
                session.commit()
            except IntegrityError:
                return False
        return True

    def get(self, message_id: int) -> InboundMessage | None:
        with Session(self._engine) as session:
            return session.get(InboundMessage, message_id)

    def acknowledged(self, update_id: int, message_id: int) -> None:
        """The poller's "Ricevuto" for this update was sent as `message_id` (#255)."""
        with Session(self._engine) as session:
            row = session.exec(
                select(InboundMessage).where(InboundMessage.telegram_update_id == update_id)
            ).first()
            if row is not None:
                row.ack_message_id = message_id
                session.add(row)
                session.commit()

    def sent_as(self, chat_id: int, message_id: int) -> InboundMessage | None:
        """The user's own message with this Telegram id, as first sent (not an edit)."""
        query = select(InboundMessage).where(
            InboundMessage.chat_id == chat_id,
            InboundMessage.message_id == message_id,
            col(InboundMessage.edited).is_(False),
            InboundMessage.kind != "callback",
        )
        with Session(self._engine) as session:
            return session.exec(query).first()

    def acknowledged_by(self, message_id: int) -> InboundMessage | None:
        """The message the poller's "Ricevuto" `message_id` was for."""
        query = select(InboundMessage).where(InboundMessage.ack_message_id == message_id)
        with Session(self._engine) as session:
            return session.exec(query).first()

    def sent_just_before(
        self, chat_id: int, when: datetime, window: timedelta, before_update: int
    ) -> InboundMessage | None:
        """The newest message the user sent at most `window` before `when`, and before the update
        `before_update` (the reply itself): what the relay's "Ricevuto", sent at once but with no
        id the app learns, was for (#255)."""
        end = when.astimezone(UTC)
        start = end - window
        query = (
            select(InboundMessage)
            .where(
                InboundMessage.chat_id == chat_id,
                col(InboundMessage.edited).is_(False),
                col(InboundMessage.media).is_(None),
                InboundMessage.kind != "callback",
                InboundMessage.telegram_update_id < before_update,
                col(InboundMessage.sent_at) >= start,
                col(InboundMessage.sent_at) <= end,
            )
            .order_by(col(InboundMessage.telegram_update_id).desc())
        )
        with Session(self._engine) as session:
            return session.exec(query).first()

    def original(self, edit: InboundMessage) -> InboundMessage | None:
        """The message an edit changes: the same message id in the same chat, not an edit."""
        query = select(InboundMessage).where(
            InboundMessage.chat_id == edit.chat_id,
            InboundMessage.message_id == edit.message_id,
            col(InboundMessage.edited).is_(False),
        )
        with Session(self._engine) as session:
            return session.exec(query).first()

    def apply_edit(self, edit: InboundMessage, original: InboundMessage, when: datetime) -> None:
        """An edit of a message not read yet: its new text goes into the original, and the edit is
        handled, in one transaction (#254). What it replies to can't change with an edit."""
        with Session(self._engine) as session:
            target = session.get(InboundMessage, original.id)
            done = session.get(InboundMessage, edit.id)
            if target is None or done is None:
                return
            target.text = edit.text
            done.processed_at = when
            session.add_all([target, done])
            session.commit()

    def pending(self) -> list[InboundMessage]:
        query = (
            select(InboundMessage)
            .where(col(InboundMessage.processed_at).is_(None))
            .order_by(col(InboundMessage.telegram_update_id))
        )
        with Session(self._engine) as session:
            return list(session.exec(query).all())

    def mark_processed(self, *message_ids: int, when: datetime) -> None:
        """Handled, all of them in one transaction (/annulla and the message it cancels, #253)."""
        with Session(self._engine) as session:
            for message_id in message_ids:
                row = session.get(InboundMessage, message_id)
                if row is not None and row.processed_at is None:
                    row.processed_at = when
                    session.add(row)
            session.commit()

    def attempt_failed(self, message_id: int, error: str, when: datetime) -> bool:
        """Count one failed try at reading a message; True when it is now given up: handled, and
        listed as failed in the Inbox until retried or dismissed (#252)."""
        with Session(self._engine) as session:
            row = session.get(InboundMessage, message_id)
            if row is None:
                return False
            row.attempts += 1
            row.error = error[:300]
            given_up = row.attempts >= MAX_ATTEMPTS
            if given_up:
                row.processed_at = row.failed_at = when
            session.add(row)
            session.commit()
            return given_up

    def give_up(self, message_id: int, error: str, when: datetime) -> None:
        """Handled at once, listed as failed: retrying would fail the same way."""
        with Session(self._engine) as session:
            row = session.get(InboundMessage, message_id)
            if row is not None:
                row.error, row.processed_at, row.failed_at = error[:300], when, when
                session.add(row)
                session.commit()

    def failed(self) -> list[InboundMessage]:
        """Messages given up and not dismissed, newest first (the Inbox's list)."""
        query = (
            select(InboundMessage)
            .where(col(InboundMessage.failed_at).is_not(None))
            .order_by(col(InboundMessage.telegram_update_id).desc())
        )
        with Session(self._engine) as session:
            return list(session.exec(query).all())

    def _failed_row(self, session: Session, message_id: int) -> InboundMessage:
        row = session.get(InboundMessage, message_id)
        if row is None:
            raise NotFound(f"inbound message {message_id} not found")
        if row.failed_at is None:
            raise Conflict("error.messageNotFailed", "the message is not failed")
        return row

    def retry(self, message_id: int) -> None:
        """Back in the queue with fresh tries."""
        with Session(self._engine) as session:
            row = self._failed_row(session, message_id)
            row.processed_at = row.failed_at = row.error = None
            row.attempts = 0
            session.add(row)
            session.commit()

    def dismiss(self, message_id: int) -> None:
        """Off the Inbox's list; the message stays stored, handled."""
        with Session(self._engine) as session:
            row = self._failed_row(session, message_id)
            row.failed_at = None
            session.add(row)
            session.commit()

    def download_failed(self, update_id: int) -> bool:
        """Count one failed download of an update's file; True when it is now given up."""
        key = f"{DOWNLOAD_TRIES}{update_id}"
        tries = int(self._get(key) or 0) + 1
        if tries >= MAX_ATTEMPTS:
            self._forget(key)
            return True
        self._set(key, str(tries))
        return False

    def downloaded(self, update_id: int) -> None:
        self._forget(f"{DOWNLOAD_TRIES}{update_id}")

    def _forget(self, key: str) -> None:
        with Session(self._engine) as session:
            row = session.get(AppState, key)
            if row is not None:
                session.delete(row)
                session.commit()

    def last_poll_at(self) -> datetime | None:
        value = self._get(LAST_POLL)
        return _utc(datetime.fromisoformat(value)) if value else None

    def set_last_poll_at(self, when: datetime) -> None:
        self._set(LAST_POLL, when.isoformat())

    def relay_status(self) -> tuple[datetime | None, str | None]:
        """The relay's last successful read and the last error since, if any (#243)."""
        last = self._get(RELAY_LAST_READ)
        return (_utc(datetime.fromisoformat(last)) if last else None), (
            self._get(RELAY_ERROR) or None
        )

    def relay_read(self, when: datetime) -> None:
        self._set(RELAY_LAST_READ, when.isoformat())
        self._set(RELAY_ERROR, "")

    def relay_failed(self, error: str) -> None:
        self._set(RELAY_ERROR, error[:300])
