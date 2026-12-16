"""Event alerts sent, in SQLite (#173): the keys already sent, so each event goes out once."""

from datetime import datetime

from sqlalchemy import Engine
from sqlmodel import Session, col, select

from lodestar.adapters.db.tables import SentAlertRow


class SentAlertRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def sent_keys(self) -> set[str]:
        with Session(self._engine) as session:
            return set(session.exec(select(SentAlertRow.key)).all())

    def add(self, key: str, kind: str, text: str, sent_at: datetime) -> None:
        with Session(self._engine) as session:
            session.add(SentAlertRow(key=key, kind=kind, text=text, sent_at=sent_at))
            session.commit()

    def remove(self, key: str) -> None:
        """Not sent after all (the send failed): it goes out next time."""
        with Session(self._engine) as session:
            row = session.get(SentAlertRow, key)
            if row is not None:
                session.delete(row)
                session.commit()

    def texts(self) -> list[str]:
        """Every alert sent, oldest first."""
        with Session(self._engine) as session:
            rows = session.exec(select(SentAlertRow).order_by(col(SentAlertRow.sent_at))).all()
            return [r.text for r in rows]
