"""A save sent twice with the same idempotency key creates one row (#261): the first answer
is kept 24 hours and given back to a repeat, such as a retry after a lost response."""

import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from pydantic import BaseModel
from sqlalchemy import Engine
from sqlmodel import Session, col, delete

from lodestar.adapters.db.tables import IdempotencyKey

KEPT = timedelta(hours=24)
_LOCK = threading.Lock()  # a repeat arriving while the first is saving waits for its answer


def once[M: BaseModel](
    engine: Engine,
    route: str,
    key: str | None,
    model: type[M],
    save: Callable[[], M],
    now: datetime | None = None,
) -> M:
    """`save()`'s answer, or the one kept for `key`. Without a key, just `save()`. A save that
    raises keeps nothing, so a retry tries again."""
    if not key:
        return save()
    when = (now or datetime.now(UTC)).astimezone(UTC)
    with _LOCK:
        with Session(engine) as session:  # committed before saving: the save opens its own
            old = delete(IdempotencyKey).where(col(IdempotencyKey.created_at) < when - KEPT)
            session.exec(old)
            kept = session.get(IdempotencyKey, (route, key[:100]))
            session.commit()
            if kept is not None:
                return model.model_validate_json(kept.response)
        answer = save()
        with Session(engine) as session:
            response = answer.model_dump_json()
            session.add(
                IdempotencyKey(route=route, key=key[:100], response=response, created_at=when)
            )
            session.commit()
        return answer
