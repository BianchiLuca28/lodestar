"""Turn pending inbound messages into drafts with the parse graph (design §6.1).

A reply to a pending draft's Telegram message is a correction: a new version of that draft
(step 6). Replies to decided drafts are answered by the Telegram job and never reach here.

A receipt photo (#141) is read first (#140: OCR model, then the parse model's fields, checked in
code), written as the message the user would send, caption first, and parsed like one. A photo
whose total can't be read gets a reply and no draft: an amount is never guessed.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime

from langchain_core.language_models import BaseChatModel

from lodestar.adapters.db.drafts_repo import DraftRepository, MessageAlreadyHandled, StoredDraft
from lodestar.adapters.db.examples_index import ExampleIndex
from lodestar.adapters.db.inbound_repo import InboundRepository
from lodestar.adapters.db.tables import InboundMessage
from lodestar.adapters.job_status import describe
from lodestar.adapters.llm import model_unreachable
from lodestar.adapters.outage import Outage
from lodestar.adapters.receipt_store import ReceiptStore
from lodestar.adapters.telegram import command_of
from lodestar.ai.graphs.parse_message import (
    ParseContext,
    Retriever,
    correct_draft,
    parse_message,
)
from lodestar.domain.errors import Conflict
from lodestar.jobs.receipt_drafts import draft_receipt
from lodestar.jobs.telegram_drafts import CLOSED
from lodestar.jobs.telegram_replies import reply_target

log = logging.getLogger(__name__)

PHOTO_KINDS = ("photo", "document")  # an image sent as a file is a photo too
UNREADABLE = (
    "🧾 Non riesco a leggere il totale di questo scontrino: scrivimelo come messaggio "
    "(es. «pizzeria 46,30»)."
)
NO_VISION = "🧾 La lettura degli scontrini non è attiva: imposta models.vision in settings.yaml."
CANT_READ = "⚠️ Non riesco a leggere questo messaggio: rimandalo o aggiungilo dall'Inbox"


@dataclass(frozen=True)
class Receipts:
    """What reading a receipt photo needs (#141)."""

    vision: BaseChatModel | None  # the OCR model (models.vision); None: not configured
    store: ReceiptStore
    say: Callable[[int, str], object]  # (chat id, text): a reply in the chat


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _original_sent_at(stored: StoredDraft, inbound: InboundRepository) -> datetime:
    original = inbound.get(stored.draft.inbound_message_id or -1)
    return _utc(original.sent_at if original else stored.draft.created_at)


def parse_pending(
    model: BaseChatModel,
    ctx: ParseContext,
    inbound: InboundRepository,
    drafts: DraftRepository,
    retriever: Retriever | None = None,
    trip_tag_at: Callable[[datetime], str | None] | None = None,
    receipts: Receipts | None = None,
    say: Callable[[int, str], object] | None = None,
    outage: Outage | None = None,
) -> int:
    """Draft or correct every pending message; returns how many were handled.

    A message that fails is tried again on the next runs and given up after a few, with a note
    to the user, so it never blocks the ones after it (#252). Only an unreachable model stops
    the run: every message waits for it. `trip_tag_at` gives the trip tag active when a message
    was sent (trip mode, §7); `say` replies in the chat (defaults to the receipts' one).
    """
    tell = say or (receipts.say if receipts else None)
    handled = 0
    if outage is not None and not outage.due(datetime.now(UTC)):
        return 0  # the model is down: tried again after the wait (#261)
    for message in inbound.pending():
        assert message.id is not None
        if message.edited and message.kind != "text":
            continue  # a caption edited: the edits job answers it
        if message.kind in PHOTO_KINDS:
            if message.file_path is None:  # a file that is no image: answered by the poller
                inbound.mark_processed(message.id, when=datetime.now(UTC))
                continue
            if receipts is None:
                continue
        elif message.kind != "text":
            continue  # button presses are handled elsewhere
        elif not (message.text or "").strip():
            inbound.mark_processed(message.id, when=datetime.now(UTC))  # nothing to read
            continue
        elif command_of(message.text or "") is not None:
            continue  # commands are the Telegram command job's
        try:
            done = _handle(
                model, ctx, message, inbound, drafts, retriever, trip_tag_at, receipts, tell
            )
            if outage is not None:
                outage.ok(datetime.now(UTC))
        except MessageAlreadyHandled:  # /annulla while the model read it: nothing saved (#262)
            log.info("message %s was cancelled while it was read", message.id)
            continue
        except Exception as error:
            if model_unreachable(error):
                if outage is None:
                    log.warning("the model is unreachable; messages stay pending (%s)", error)
                else:  # logged once, retried with a growing wait (#261)
                    outage.failed(error, datetime.now(UTC))
                break
            log.warning("reading message %s failed: %r", message.id, error)
            if inbound.attempt_failed(
                message.id, f"{type(error).__name__}: {error}", datetime.now(UTC)
            ):
                _tell(tell, message.chat_id, CANT_READ)
            continue
        if done:
            inbound.mark_processed(message.id, when=datetime.now(UTC))
            handled += 1
    return handled


def _tell(say: Callable[[int, str], object] | None, chat_id: int, text: str) -> None:
    if say is None:
        return
    try:
        say(chat_id, text)
    except Exception as error:  # the message is already given up; the reply is best effort
        log.warning("Telegram reply failed: %s", error)


def _handle(
    model: BaseChatModel,
    ctx: ParseContext,
    message: InboundMessage,
    inbound: InboundRepository,
    drafts: DraftRepository,
    retriever: Retriever | None,
    trip_tag_at: Callable[[datetime], str | None] | None,
    receipts: Receipts | None,
    tell: Callable[[int, str], object] | None = None,
) -> bool:
    """One message → a draft, a correction or a reply; False when it is left to another job."""
    if message.edited:
        return _edit_draft(model, ctx, message, inbound, drafts, retriever, trip_tag_at)
    if message.kind in PHOTO_KINDS:
        assert receipts is not None
        sent_at = _utc(message.sent_at)
        current = replace(ctx, trip_tag=trip_tag_at(sent_at)) if trip_tag_at else ctx
        _draft_receipt(model, current, message, receipts, drafts, retriever)
        return True
    text = message.text or ""
    replying = reply_target(message, inbound, drafts)
    target = replying.draft
    if replying.other_bot_message or (target is not None and target.draft.status != "pending"):
        return False  # answered by the Telegram job, without the LLM
    # A correction's dates and trip are the original message's, not the reply's.
    sent_at = _original_sent_at(target, inbound) if target else _utc(message.sent_at)
    current = replace(ctx, trip_tag=trip_tag_at(sent_at)) if trip_tag_at else ctx
    if target is None:
        result = parse_message(model, current, text, sent_at, retriever)
        drafts.create(
            result.lines,
            source="telegram",
            origin_text=text,
            review_note=result.review_note,
            inbound_message_id=message.id,
        )
        return True
    assert target.draft.id is not None
    result = correct_draft(
        model, current, target.draft.origin_text or "", target.lines, text, sent_at, retriever
    )
    try:
        drafts.add_version(
            target.draft.id,
            result.lines,
            "ai",
            result.review_note,
            resend=True,
            handled_message_id=message.id,  # saved together: never corrected twice (#253)
        )
    except Conflict:  # decided in the Inbox while the model was answering: say so (#255)
        status = drafts.get(target.draft.id).draft.status
        _tell(tell, message.chat_id, f"Bozza #{target.draft.id} {CLOSED[status]}")
    return True


def _edit_draft(
    model: BaseChatModel,
    ctx: ParseContext,
    message: InboundMessage,
    inbound: InboundRepository,
    drafts: DraftRepository,
    retriever: Retriever | None,
    trip_tag_at: Callable[[datetime], str | None] | None,
) -> bool:
    """An edit of a message that became a pending draft (#254): the edited text is read again as
    a whole message, dated as the original, and becomes the draft's next version. Anything else
    is the edits job's."""
    original = inbound.original(message)
    target = drafts.by_inbound_message(original.id) if original and original.id else None
    if original is None or target is None or target.draft.status != "pending":
        return False
    assert target.draft.id is not None
    text = message.text or ""
    sent_at = _utc(original.sent_at)
    current = replace(ctx, trip_tag=trip_tag_at(sent_at)) if trip_tag_at else ctx
    result = parse_message(model, current, text, sent_at, retriever)
    try:
        drafts.add_version(
            target.draft.id,
            result.lines,
            "ai",
            result.review_note,
            resend=True,
            handled_message_id=message.id,
            origin_text=text,
        )
    except Conflict:  # decided in the Inbox while the model was answering
        return False  # the edits job answers "già approvata/rifiutata"
    return True


def _draft_receipt(
    model: BaseChatModel,
    ctx: ParseContext,
    message: InboundMessage,
    receipts: Receipts,
    drafts: DraftRepository,
    retriever: Retriever | None,
) -> None:
    """One receipt photo → a draft (source `receipt`), or a reply when it can't be read."""
    assert message.file_path is not None
    if receipts.vision is None:
        receipts.say(message.chat_id, NO_VISION)
        return
    data = receipts.store.load(message.file_path)
    draft = (
        draft_receipt(
            receipts.vision,
            model,
            ctx,
            drafts,
            message.file_path,
            data,
            _utc(message.sent_at),
            caption=message.text,
            retriever=retriever,
            inbound_message_id=message.id,
        )
        if data is not None
        else None
    )
    if draft is None:
        receipts.say(message.chat_id, UNREADABLE)


def safe_sync(index: ExampleIndex, outage: Outage | None = None) -> int:
    """Embed new transactions into the example index; a down embedder only delays it, logged
    once and retried with a growing wait (#261)."""
    now = datetime.now(UTC)
    if outage is not None and not outage.due(now):
        return 0
    try:
        added = index.sync()
    except Exception as error:
        if outage is None:
            log.warning("example index sync failed; retrying later: %s", describe(error))
        else:
            outage.failed(error, now)
        return 0
    if outage is not None:
        outage.ok(now)
    return added
