"""Chat threads, in SQLite (#188): id, title and times, for the Chat page's list.

The turns themselves are in the LangGraph checkpointer (ai/conversation.py).
"""

import datetime as dt
from dataclasses import dataclass

from sqlalchemy import Engine
from sqlmodel import Session, col, select

from lodestar.adapters.db.tables import ChatThreadRow

MAX_TITLE = 60  # characters of the first question kept as the title


@dataclass(frozen=True)
class ChatThread:
    id: str
    title: str | None  # None: no question yet
    created_at: dt.datetime  # UTC
    updated_at: dt.datetime  # UTC
    pending_question: str | None = None  # asked and not answered: running or interrupted (#256)
    pending_at: dt.datetime | None = None  # UTC


def title_of(question: str) -> str:
    """The first question as a title: on one line, cut at a word near MAX_TITLE."""
    text = " ".join(question.split())
    if len(text) <= MAX_TITLE:
        return text
    cut = text[:MAX_TITLE].rsplit(" ", 1)[0] or text[:MAX_TITLE]
    return cut.rstrip(" ,.;:") + "…"


def _utc(value: dt.datetime) -> dt.datetime:
    return value.replace(tzinfo=dt.UTC) if value.tzinfo is None else value.astimezone(dt.UTC)


def _out(row: ChatThreadRow) -> ChatThread:
    pending_at = _utc(row.pending_at) if row.pending_at is not None else None
    return ChatThread(row.id, row.title, _utc(row.created_at), _utc(row.updated_at),
                      row.pending_question, pending_at)  # fmt: skip


class ChatThreadRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def list(self) -> list[ChatThread]:
        """Every thread, the one with the latest question first."""
        with Session(self._engine) as session:
            query = select(ChatThreadRow).order_by(col(ChatThreadRow.updated_at).desc())
            return [_out(r) for r in session.exec(query).all()]

    def get(self, thread_id: str) -> ChatThread | None:
        with Session(self._engine) as session:
            row = session.get(ChatThreadRow, thread_id)
            return _out(row) if row is not None else None

    def create(self, thread_id: str, now: dt.datetime, title: str | None = None) -> ChatThread:
        with Session(self._engine) as session:
            row = ChatThreadRow(id=thread_id, title=title, created_at=now,
                                updated_at=now)  # fmt: skip
            session.add(row)
            session.commit()
            return _out(row)

    def asked(self, thread_id: str, question: str, now: dt.datetime) -> None:
        """A question was asked: the thread moves up, gets its title if it has none, and keeps
        the question as pending until its answer is stored (#256)."""
        with Session(self._engine) as session:
            row = session.get(ChatThreadRow, thread_id)
            if row is None:
                return
            row.updated_at = now
            row.pending_question, row.pending_at = question, now
            if row.title is None:
                row.title = title_of(question)
            session.add(row)
            session.commit()

    def answered(self, thread_id: str) -> None:
        """The pending question's answer is stored: nothing is left pending."""
        with Session(self._engine) as session:
            row = session.get(ChatThreadRow, thread_id)
            if row is None:
                return
            row.pending_question, row.pending_at = None, None
            session.add(row)
            session.commit()

    def rename(self, thread_id: str, title: str) -> ChatThread | None:
        with Session(self._engine) as session:
            row = session.get(ChatThreadRow, thread_id)
            if row is None:
                return None
            row.title = title
            session.add(row)
            session.commit()
            return _out(row)

    def delete(self, thread_id: str) -> bool:
        with Session(self._engine) as session:
            row = session.get(ChatThreadRow, thread_id)
            if row is None:
                return False
            session.delete(row)
            session.commit()
            return True
