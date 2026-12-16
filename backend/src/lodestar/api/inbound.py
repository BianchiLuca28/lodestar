"""Telegram messages the app gave up reading (#252): listed in the Inbox, retried or dismissed."""

import datetime as dt
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from lodestar.adapters.db.inbound_repo import InboundRepository
from lodestar.adapters.db.tables import InboundMessage

router = APIRouter(prefix="/api/inbound", tags=["inbound"])


def get_inbound(request: Request) -> InboundRepository:
    return InboundRepository(request.app.state.engine)


Inbound = Annotated[InboundRepository, Depends(get_inbound)]


class FailedMessageOut(BaseModel):
    id: int
    kind: Literal["text", "photo"]  # an image sent as a file is a photo too
    text: str | None  # the message, or a photo's caption
    sent_at: dt.datetime
    failed_at: dt.datetime
    error: str | None  # the last failure, for the curious; the UI shows a short note


def _utc(value: dt.datetime) -> dt.datetime:
    return value if value.tzinfo else value.replace(tzinfo=dt.UTC)


def _out(row: InboundMessage) -> FailedMessageOut:
    assert row.id is not None and row.failed_at is not None
    return FailedMessageOut(
        id=row.id,
        kind="text" if row.kind == "text" else "photo",
        text=row.text,
        sent_at=_utc(row.sent_at),
        failed_at=_utc(row.failed_at),
        error=row.error,
    )


@router.get("/failed")
def list_failed(inbound: Inbound) -> list[FailedMessageOut]:
    return [_out(row) for row in inbound.failed()]


@router.post("/{message_id}/retry", status_code=204)
def retry_message(message_id: int, inbound: Inbound) -> None:
    """Back in the queue with fresh tries: the next Telegram run reads it again."""
    inbound.retry(message_id)


@router.post("/{message_id}/dismiss", status_code=204)
def dismiss_message(message_id: int, inbound: Inbound) -> None:
    inbound.dismiss(message_id)
