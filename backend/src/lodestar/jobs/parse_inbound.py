"""Turn pending inbound messages into drafts with the parse graph (design §6.1).

A reply to a pending draft's Telegram message is a correction: a new version of that draft
(step 6). Replies to decided drafts are answered by the Telegram job and never reach here.
"""

import logging
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime

from langchain_core.language_models import BaseChatModel

from lodestar.adapters.db.drafts_repo import DraftRepository, StoredDraft
from lodestar.adapters.db.examples_index import ExampleIndex
from lodestar.adapters.db.inbound_repo import InboundRepository
from lodestar.adapters.db.tables import InboundMessage
from lodestar.adapters.telegram import command_of, replied_message_id
from lodestar.ai.graphs.parse_message import (
    ParseContext,
    Retriever,
    correct_draft,
    parse_message,
)
from lodestar.domain.errors import Conflict

log = logging.getLogger(__name__)

PARSED_KINDS = ("text", "photo")  # a photo's caption is parsed; receipts themselves come in v0.4


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def corrected_draft(message: InboundMessage, drafts: DraftRepository) -> StoredDraft | None:
    """The draft this message replies to on Telegram, if it is one."""
    target = replied_message_id(message.raw)
    return drafts.by_telegram_message(target) if target is not None else None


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
) -> int:
    """Draft or correct every pending message; stop at the first model failure, retry later.

    `trip_tag_at` gives the trip tag active when a message was sent (trip mode, §7).
    """
    handled = 0
    for message in inbound.pending():
        assert message.id is not None
        if message.kind not in PARSED_KINDS or not message.text:
            continue  # button presses and bare files are handled elsewhere
        if command_of(message.text) is not None:
            continue  # commands are the Telegram command job's
        target = corrected_draft(message, drafts)
        if target is not None and target.draft.status != "pending":
            continue  # answered by the Telegram job, without the LLM
        # A correction's dates and trip are the original message's, not the reply's.
        sent_at = _original_sent_at(target, inbound) if target else _utc(message.sent_at)
        current = replace(ctx, trip_tag=trip_tag_at(sent_at)) if trip_tag_at else ctx
        try:
            if target is not None:
                result = correct_draft(
                    model,
                    current,
                    target.draft.origin_text or "",
                    target.lines,
                    message.text,
                    sent_at,
                    retriever,
                )
            else:
                result = parse_message(model, current, message.text, sent_at, retriever)
        except Exception:
            log.exception("parsing failed; message %s stays pending", message.id)
            break
        if target is not None:
            assert target.draft.id is not None
            try:
                drafts.add_version(
                    target.draft.id, result.lines, "ai", result.review_note, resend=True
                )
            except Conflict:  # decided in the Inbox while the model was answering
                log.info("draft %s was decided meanwhile; correction dropped", target.draft.id)
        else:
            drafts.create(
                result.lines,
                source="telegram",
                origin_text=message.text,
                review_note=result.review_note,
                inbound_message_id=message.id,
            )
        inbound.mark_processed(message.id, datetime.now(UTC))
        handled += 1
    return handled


def safe_sync(index: ExampleIndex) -> int:
    """Embed new transactions into the example index; a down embedder only delays it."""
    try:
        return index.sync()
    except Exception:
        log.warning("example index sync failed; retrying later", exc_info=True)
        return 0
