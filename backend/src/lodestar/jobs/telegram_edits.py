"""Edited Telegram messages (#254): an edit changes its message, or the draft made from it.

Needs no LLM, so it runs before commands and parsing:
- the message isn't read yet: the new text replaces it, and it's read as edited;
- it became a pending draft (from a text): left to the parser, which reads the edited text again
  as a whole message and makes it the draft's next version;
- the draft is approved or rejected: the user is told where to go, as for a reply;
- anything else (a command already run, a correction, a receipt already read, a message the app
  never saw): not applied, and the user is told to send it again.
"""

import logging
from datetime import UTC, datetime

from lodestar.adapters.db.drafts_repo import DraftRepository
from lodestar.adapters.db.inbound_repo import InboundRepository
from lodestar.adapters.telegram import TelegramClient
from lodestar.jobs.telegram_drafts import CLOSED, best_effort

log = logging.getLogger(__name__)

NOT_APPLIED = (
    "✏️ Modifica non applicata: rimanda il messaggio, o rispondi alla bozza per correggerla"
)


def apply_edits(client: TelegramClient, inbound: InboundRepository, drafts: DraftRepository) -> int:
    """Apply or answer every pending edit, in the order sent; returns how many were handled."""
    handled = 0
    for edit in inbound.pending():
        if not edit.edited or edit.id is None:
            continue
        now = datetime.now(UTC)
        original = inbound.original(edit)
        if original is not None and original.id is not None and original.processed_at is None:
            inbound.apply_edit(edit, original, now)
            handled += 1
            continue
        draft = None
        if original is not None and original.id is not None:
            draft = drafts.by_inbound_message(original.id)
            if draft is not None and draft.draft.status == "pending" and original.kind == "text":
                continue  # the parser makes it the draft's next version
        if draft is not None and draft.draft.status != "pending":
            reply = f"Bozza #{draft.draft.id} {CLOSED[draft.draft.status]}"
        else:
            reply = NOT_APPLIED
        inbound.mark_processed(edit.id, when=now)  # first: answered once (#253)
        best_effort(client.send_message, edit.chat_id, reply)
        handled += 1
    return handled
