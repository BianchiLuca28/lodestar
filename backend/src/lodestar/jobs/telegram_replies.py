"""What a Telegram reply points at (#255), however the user made it.

A reply corrects a draft when it answers the draft's own message, the user's message the draft
was made from, or the "Ricevuto" for that message. The poller keeps each "Ricevuto"'s id; the
relay sends its own without telling the app, so its "Ricevuto" is matched to the message the user
sent just before it. A reply to any other bot message (a digest, an alert, /stato) gets a hint
and never becomes an expense.
"""

from dataclasses import dataclass
from datetime import timedelta

from lodestar.adapters.db.drafts_repo import DraftRepository, StoredDraft
from lodestar.adapters.db.inbound_repo import InboundRepository
from lodestar.adapters.db.tables import InboundMessage
from lodestar.adapters.telegram import replied_to

HINT = "Per correggere una spesa rispondi al messaggio della bozza"
RICEVUTO = "📥 Ricevuto"
RELAY_WINDOW = timedelta(seconds=10)  # the relay answers at once


@dataclass(frozen=True)
class ReplyTarget:
    draft: StoredDraft | None = None  # the draft the reply is about
    other_bot_message: bool = False  # a bot message that is no draft: answered with HINT


def reply_target(
    message: InboundMessage, inbound: InboundRepository, drafts: DraftRepository
) -> ReplyTarget:
    """What `message` replies to; an empty target for a message that replies to nothing, or to
    one of the user's messages that never became a draft (it is then a new message)."""
    replied = replied_to(message.raw)
    if replied is None:
        return ReplyTarget()
    if (shown := drafts.by_telegram_message(replied.message_id)) is not None:
        return ReplyTarget(draft=shown)
    if not replied.from_bot:
        own = inbound.sent_as(message.chat_id, replied.message_id)
        return ReplyTarget(draft=_draft_of(own, drafts))
    acked = inbound.acknowledged_by(replied.message_id)
    if acked is None and replied.text.startswith(RICEVUTO):
        acked = inbound.sent_just_before(
            message.chat_id, replied.sent_at, RELAY_WINDOW, message.telegram_update_id
        )
    draft = _draft_of(acked, drafts)
    return ReplyTarget(draft=draft) if draft else ReplyTarget(other_bot_message=True)


def _draft_of(source: InboundMessage | None, drafts: DraftRepository) -> StoredDraft | None:
    if source is None or source.id is None:
        return None
    return drafts.by_inbound_message(source.id)
