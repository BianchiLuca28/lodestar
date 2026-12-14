"""Inbound Telegram messages and the last-poll time in SQLite."""

import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Engine, func
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from lodestar.adapters.db.tables import AppState, InboundMessage
from lodestar.adapters.telegram import ParsedUpdate

LAST_POLL = "telegram.last_poll_at"
LAST_UPDATE = "telegram.last_update_id"
# The relay (#243): the last successful read, and the last failure (cleared by a success).
RELAY_LAST_READ = "relay.last_read_at"
RELAY_ERROR = "relay.error"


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

    def pending(self) -> list[InboundMessage]:
        query = (
            select(InboundMessage)
            .where(col(InboundMessage.processed_at).is_(None))
            .order_by(col(InboundMessage.telegram_update_id))
        )
        with Session(self._engine) as session:
            return list(session.exec(query).all())

    def mark_processed(self, message_id: int, when: datetime) -> None:
        with Session(self._engine) as session:
            row = session.get(InboundMessage, message_id)
            if row is not None:
                row.processed_at = when
                session.add(row)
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
