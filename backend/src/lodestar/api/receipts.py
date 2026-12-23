"""Receipt photos uploaded in the Inbox (issue #142, design §8): each one is read like a
Telegram photo (#141) and becomes a `receipt` draft with its photo, never sent to the chat.

One photo per request, read while the request waits (the OCR and parse models take seconds
to a minute); the Inbox sends them one at a time and shows each one's outcome. Dates resolve
against when the photo was taken (its EXIF data), else the upload time (the user, 06/12/2026).
"""

import logging
import threading
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Query, Request, status
from fastapi.concurrency import run_in_threadpool

from lodestar.adapters.db.drafts_repo import DraftRepository, StoredDraft
from lodestar.adapters.db.trips_repo import TripRepository
from lodestar.adapters.images import taken_at
from lodestar.adapters.receipt_store import ReceiptStore, names_for, upload_stem
from lodestar.ai.graphs.parse_message import ParseContext
from lodestar.api.drafts import DraftOut, _out
from lodestar.api.transactions import ERRORS
from lodestar.domain.errors import Conflict, FieldError, Unavailable
from lodestar.jobs.receipt_drafts import draft_receipt

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/receipts", tags=["receipts"], responses=ERRORS)

MAX_BYTES = 25 * 1024 * 1024  # a full-size phone photo is 3-12 MB
# Why the same file can't be read again (#257), by the status of the draft it already made.
ALREADY = {"pending": "error.receiptInInbox", "approved": "error.receiptRecorded"}


class Reading:
    """The uploads being read now, by file name: a second upload of one is refused."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._names: set[str] = set()

    def claim(self, stem: str) -> None:
        with self._lock:
            if stem in self._names:
                raise Conflict("error.receiptReading", f"{stem} is still being read")
            self._names.add(stem)

    def release(self, stem: str) -> None:
        with self._lock:
            self._names.discard(stem)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses={503: {"description": "The OCR or parse model is off or not configured"}},
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
            },
        }
    },
)
async def upload_receipt(
    request: Request, file_name: Annotated[str, Query(min_length=1, max_length=255)]
) -> DraftOut:
    """Read one receipt photo (JPEG, PNG, HEIC, WebP) into a pending `receipt` draft."""
    state = request.app.state
    if state.vision is None:
        raise Unavailable("error.noVisionModel", "no OCR model: set models.vision in settings.yaml")
    data = await request.body()
    if not data or len(data) > MAX_BYTES:
        raise FieldError("error.notImage", "file", f"{file_name}: empty or larger than 25 MB")
    now = datetime.now(UTC)
    taken = taken_at(data)
    sent_at = min(taken, now) if taken else now
    store: ReceiptStore = state.photos
    repo = DraftRepository(state.engine)
    stem = upload_stem(data)
    reading: Reading = state.receipts_reading
    reading.claim(stem)  # 409 while the same file is still being read
    try:
        return await _read(request, file_name, data, stem, sent_at, store, repo)
    finally:
        reading.release(stem)


async def _read(
    request: Request,
    file_name: str,
    data: bytes,
    stem: str,
    sent_at: datetime,
    store: ReceiptStore,
    repo: DraftRepository,
) -> DraftOut:
    state = request.app.state
    for earlier in repo.by_photo(names_for(stem)):
        key = ALREADY.get(earlier.draft.status)
        if key is not None:  # a rejected one may be read again
            raise Conflict(key, f"{file_name} is already draft {earlier.draft.id}")
    name = store.save(stem, data)
    if name is None:
        raise FieldError("error.notImage", "file", f"{file_name} is not an image")
    context: Callable[[], ParseContext] = state.parse_context
    trips = TripRepository(state.engine)

    def read() -> StoredDraft | None:
        ctx = replace(context(), trip_tag=trips.tag_at(sent_at))  # a trip's receipt keeps its tag
        photo = store.load(name)
        assert photo is not None
        return draft_receipt(state.vision, state.parser, ctx, repo, name, photo, sent_at,
                             retriever=state.examples.nearest)  # fmt: skip

    def forget() -> None:  # a rejected draft of the same file keeps showing its photo
        if not repo.by_photo([name]):
            store.remove(name)

    try:
        stored = await run_in_threadpool(read)
    except Exception as exc:
        forget()
        log.warning("reading %s failed", file_name, exc_info=True)
        raise Unavailable("error.modelUnavailable", "the model server did not answer") from exc
    if stored is None:
        forget()
        raise FieldError("error.receiptUnreadable", "file", f"{file_name}: total not readable")
    return _out(stored, repo)
