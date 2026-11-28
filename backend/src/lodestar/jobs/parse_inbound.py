"""Turn pending inbound messages into drafts with the parse graph (design §6.1).

A reply to a pending draft's Telegram message is a correction: a new version of that draft
(step 6). Replies to decided drafts are answered by the Telegram job and never reach here.
"""

import logging
from datetime import UTC, datetime

from langchain_core.language_models import BaseChatModel

from lodestar.adapters.db.drafts_repo import DraftRepository, StoredDraft
from lodestar.adapters.db.examples_index import ExampleIndex
from lodestar.adapters.db.inbound_repo import InboundRepository
from lodestar.adapters.db.tables import InboundMessage
from lodestar.adapters.telegram import replied_message_id
from lodestar.ai.graphs.parse_message import (
    ParseContext,
    ParseResult,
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


def _correct(
    model: BaseChatModel,
    ctx: ParseContext,
    stored: StoredDraft,
    correction: str,
    inbound: InboundRepository,
    retriever: Retriever | None,
) -> ParseResult:
    # Dates count from the original message, not from the reply.
    original = inbound.get(stored.draft.inbound_message_id or -1)
    sent_at = _utc(original.sent_at if original else stored.draft.created_at)
    return correct_draft(
        model, ctx, stored.draft.origin_text or "", stored.lines, correction, sent_at, retriever
    )


def parse_pending(
    model: BaseChatModel,
    ctx: ParseContext,
    inbound: InboundRepository,
    drafts: DraftRepository,
    retriever: Retriever | None = None,
) -> int:
    """Draft or correct every pending message; stop at the first model failure, retry later."""
    handled = 0
    for message in inbound.pending():
        assert message.id is not None
        if message.kind not in PARSED_KINDS or not message.text:
            continue  # button presses and bare files are handled elsewhere
        target = corrected_draft(message, drafts)
        if target is not None and target.draft.status != "pending":
            continue  # answered by the Telegram job, without the LLM
        try:
            if target is not None:
                result = _correct(model, ctx, target, message.text, inbound, retriever)
            else:
                result = parse_message(model, ctx, message.text, _utc(message.sent_at), retriever)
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
