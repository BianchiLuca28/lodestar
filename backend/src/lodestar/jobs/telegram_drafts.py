"""Drafts on Telegram: each new draft is sent with ✅/❌, and a button press decides it (§7).

A press goes through the same approval as the Inbox (`DraftRepository.approve`), so a draft
already decided in the Inbox can't be approved twice: the press only updates the message.
"""

import json
import logging
import re
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal

from lodestar.adapters.db.drafts_repo import DraftRepository, StoredDraft
from lodestar.adapters.db.inbound_repo import InboundRepository
from lodestar.adapters.telegram import TelegramClient, parse_update
from lodestar.domain.drafts import possible_duplicates
from lodestar.domain.errors import Conflict, FieldError, NotFound
from lodestar.domain.ledger import Catalog, LineInput

log = logging.getLogger(__name__)

APPROVE, REJECT = "approve", "reject"
STATUS = {"approved": "✅ Approvata", "rejected": "❌ Rifiutata"}
ALREADY = {"approved": "Bozza già approvata", "rejected": "Bozza già rifiutata"}
HAS_ERRORS = "Questa bozza ha errori: correggila nell'Inbox"
UNKNOWN = "Comando non riconosciuto"
NOT_FOUND = "Bozza non trovata"
_DATA = re.compile(rf"^({APPROVE}|{REJECT}):(\d+)$")


def euro(amount: Decimal) -> str:
    """Italian format: € 1.234,56."""
    return "€ " + f"{amount:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def _line(line: LineInput) -> str:
    category = " / ".join(part for part in (line.category, line.subcategory) if part)
    parts = [
        euro(line.amount),
        f"{line.from_account or '–'} → {line.to_account or '–'}",
        category,
        line.note or "",
        line.date.strftime("%d/%m/%Y"),
        f"#{line.tag}" if line.tag else "",
    ]
    return "• " + " · ".join(p for p in parts if p)


def summary(stored: StoredDraft, drafts: DraftRepository) -> str:
    """The draft as the user reads it in the chat."""
    assert stored.draft.id is not None
    rows = [f"📝 Bozza #{stored.draft.id}", *(_line(line) for line in stored.lines)]
    if stored.draft.review_note:
        rows += [f"⚠️ {note}" for note in stored.draft.review_note.splitlines()]
    if any(possible_duplicates(line, drafts.near(line)) for line in stored.lines):
        rows.append("⚠️ possibile duplicato")
    return "\n".join(rows)


def notify_drafts(
    client: TelegramClient, drafts: DraftRepository, chat_id: int, now: datetime | None = None
) -> int:
    """Send every new Telegram draft with ✅/❌; a failed send is retried on the next tick."""
    sent = 0
    for stored in drafts.unsent_telegram():
        draft_id = stored.draft.id
        assert draft_id is not None
        buttons = [("✅ Approva", f"{APPROVE}:{draft_id}"), ("❌ Rifiuta", f"{REJECT}:{draft_id}")]
        try:
            message_id = client.send_message(chat_id, summary(stored, drafts), buttons)
        except Exception:
            log.warning(
                "sending draft %s to Telegram failed; retrying later", draft_id, exc_info=True
            )
            break
        drafts.mark_sent(draft_id, now or datetime.now(UTC), message_id)
        sent += 1
    return sent


def _decide(
    action: str, draft_id: int, drafts: DraftRepository, catalog: Catalog
) -> tuple[str, StoredDraft | None, bool]:
    """(answer for the user, the draft to show, whether it was approved now)."""
    try:
        current = drafts.get(draft_id)
    except NotFound:
        return NOT_FOUND, None, False
    try:
        if action == APPROVE:
            decided = drafts.approve(draft_id, catalog)
        else:
            decided = drafts.reject(draft_id)
    except Conflict:  # already decided, in the Inbox or by an earlier press
        return ALREADY[current.draft.status], current, False
    except FieldError:  # a draft flagged for review: fixed in the Inbox, buttons kept
        return HAS_ERRORS, None, False
    return STATUS[decided.draft.status], decided, action == APPROVE


def _telegram(call: Callable[..., None], *args: object) -> None:
    """Replies are best effort: the decision is already saved."""
    try:
        call(*args)
    except Exception:
        log.warning("Telegram reply failed", exc_info=True)


def handle_callbacks(
    client: TelegramClient,
    inbound: InboundRepository,
    drafts: DraftRepository,
    catalog: Catalog,
    on_approved: Callable[[], object] = lambda: None,
) -> int:
    """Act on stored button presses; returns how many were handled."""
    handled = 0
    for message in inbound.pending():
        if message.kind != "callback" or message.id is None:
            continue
        update = parse_update(json.loads(message.raw))
        callback_id = update.callback_id if update else None
        match = _DATA.match(message.text or "")
        if match is None:
            answer, shown, approved = UNKNOWN, None, False
        else:
            answer, shown, approved = _decide(match[1], int(match[2]), drafts, catalog)
        if callback_id:
            _telegram(client.answer_callback_query, callback_id, answer)
        if shown is not None and message.message_id is not None:
            text = f"{STATUS[shown.draft.status]}\n{summary(shown, drafts)}"
            _telegram(client.edit_message_text, message.chat_id, message.message_id, text)
        if approved:
            on_approved()  # the parser learns from what the user approved
        inbound.mark_processed(message.id, datetime.now(UTC))
        handled += 1
    return handled
