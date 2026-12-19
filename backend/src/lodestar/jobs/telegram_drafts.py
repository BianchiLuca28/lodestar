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

from lodestar.adapters.db.drafts_repo import DraftRepository, StoredDraft, StoredVersion
from lodestar.adapters.db.inbound_repo import InboundRepository
from lodestar.adapters.db.tables import InboundMessage
from lodestar.adapters.telegram import (
    TelegramClient,
    TelegramError,
    parse_update,
)
from lodestar.domain.drafts import possible_duplicates
from lodestar.domain.errors import Conflict, FieldError, NotFound
from lodestar.domain.ledger import Catalog, LineInput
from lodestar.domain.review_notes import decode
from lodestar.jobs.telegram_notes import italian
from lodestar.jobs.telegram_replies import HINT, reply_target

log = logging.getLogger(__name__)

APPROVE, REJECT = "approve", "reject"
STATUS = {"approved": "✅ Approvata", "rejected": "❌ Rifiutata"}
ALREADY = {"approved": "Bozza già approvata", "rejected": "Bozza già rifiutata"}
CLOSED = {
    "approved": "già approvata: correggila in Movimenti",
    "rejected": "già rifiutata: mandala come nuovo messaggio",
}
HAS_ERRORS = "Questa bozza ha errori: correggila nell'Inbox"
UNKNOWN = "Comando non riconosciuto"
NOT_FOUND = "Bozza non trovata"
TELEGRAM_LIMIT = 4096  # characters in one message
MAX_SENDS = 3  # sends Telegram may refuse before a draft stays in the Inbox only (#252)
SUPERSEDED = "Questa versione è superata: usa il messaggio più recente"
# "approve:12:2": the draft and the version the buttons were sent with (#255). Buttons sent before
# carry no version and decide the current one.
_DATA = re.compile(rf"^({APPROVE}|{REJECT}):(\d+)(?::(\d+))?$")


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


def summary(
    stored: StoredDraft, drafts: DraftRepository, version: StoredVersion | None = None
) -> str:
    """The draft as the user reads it in the chat: its current version, or an older one."""
    assert stored.draft.id is not None
    shown = version or stored.versions[-1]
    title = f"📝 Bozza #{stored.draft.id}" + (f" (v{shown.version})" if shown.version > 1 else "")
    rows = [title, *(_line(line) for line in shown.lines)]
    if version is not None:  # an older version: its notes no longer apply
        return "\n".join(rows)
    rows += [f"⚠️ {italian(note)}" for note in decode(stored.draft.review_note)]
    if any(possible_duplicates(line, drafts.near(line)) for line in stored.lines):
        rows.append("⚠️ possibile duplicato")
    return "\n".join(rows)


def _replaced(stored: StoredDraft) -> StoredVersion | None:
    """The newest older version sent to the chat: its message still has the buttons."""
    return next((v for v in reversed(stored.versions[:-1]) if v.telegram_message_id), None)


def fit(text: str) -> str:
    """Cut to what Telegram takes in one message; the whole draft is in the Inbox."""
    return text if len(text) <= TELEGRAM_LIMIT else text[: TELEGRAM_LIMIT - 1] + "…"


def notify_drafts(
    client: TelegramClient, drafts: DraftRepository, chat_id: int, now: datetime | None = None
) -> int:
    """Send every new Telegram draft or correction with ✅/❌. A correction's previous message is
    edited, so only one message has buttons.

    No answer from Telegram (the network): stop and retry on the next tick. A send Telegram
    refuses is counted and the next drafts go on; after a few the draft stays in the Inbox
    only (#252)."""
    when = now or datetime.now(UTC)
    sent = 0
    for stored in drafts.unsent_telegram():
        draft_id = stored.draft.id
        assert draft_id is not None
        tag = f"{draft_id}:{stored.draft.version}"  # a press on an old version is refused
        buttons = [("✅ Approva", f"{APPROVE}:{tag}"), ("❌ Rifiuta", f"{REJECT}:{tag}")]
        try:
            message_id = client.send_message(chat_id, fit(summary(stored, drafts)), buttons)
        except TelegramError as error:
            if error.status is None:
                log.warning("Telegram is unreachable; drafts are sent later (%s)", error)
                break
            log.warning("Telegram refused draft %s: %s", draft_id, error)
            if drafts.send_refused(draft_id, when, MAX_SENDS):
                log.warning("draft %s stays in the Inbox only", draft_id)
            continue
        except Exception as error:
            log.warning("sending draft %s failed; retrying later: %r", draft_id, error)
            break
        drafts.mark_sent(draft_id, when, message_id)
        if (old := _replaced(stored)) and old.telegram_message_id is not None:
            text = f"✏️ Sostituita dalla v{stored.draft.version}\n{summary(stored, drafts, old)}"
            best_effort(client.edit_message_text, chat_id, old.telegram_message_id, fit(text))
        sent += 1
    return sent


def answer_replies_to_decided(
    client: TelegramClient, inbound: InboundRepository, drafts: DraftRepository
) -> int:
    """A reply to an approved or rejected draft can't correct it: say where to go instead. A
    reply to a bot message that is no draft gets a hint (#255).

    Needs no LLM, so it runs before parsing; replies to pending drafts are left to the parser.
    """
    answered = 0
    for message in inbound.pending():
        # A photo is a new receipt; an edit is the edits job's (#254).
        if message.kind != "text" or message.id is None or message.edited:
            continue
        target = reply_target(message, inbound, drafts)
        stored = target.draft
        if stored is not None and stored.draft.status != "pending":
            text = f"Bozza #{stored.draft.id} {CLOSED[stored.draft.status]}"
        elif stored is None and target.other_bot_message:
            text = HINT
        else:
            continue
        inbound.mark_processed(message.id, when=datetime.now(UTC))  # first: answered once (#253)
        best_effort(client.send_message, message.chat_id, text)
        answered += 1
    return answered


def _corrected_before(
    draft_id: int,
    press: InboundMessage,
    waiting: list[InboundMessage],
    inbound: InboundRepository,
    drafts: DraftRepository,
) -> bool:
    """A correction of this draft (a reply or an edit) sent before the press and not applied yet:
    the press is on the version the user asked to change (#255)."""
    for message in waiting:
        if message.telegram_update_id >= press.telegram_update_id:
            break
        if message.kind != "text" or message.id is None or message.processed_at is not None:
            continue
        if message.edited:
            original = inbound.original(message)
            target = drafts.by_inbound_message(original.id) if original and original.id else None
        else:
            target = reply_target(message, inbound, drafts).draft
        if target is not None and target.draft.id == draft_id:
            return True
    return False


def _decide(
    action: str, draft_id: int, version: int | None, drafts: DraftRepository, catalog: Catalog
) -> tuple[str, StoredDraft | None, bool]:
    """(answer for the user, the draft to show, whether it was approved now)."""
    try:
        current = drafts.get(draft_id)
    except NotFound:
        return NOT_FOUND, None, False
    pending = current.draft.status == "pending"
    if pending and version is not None and version != current.draft.version:
        return SUPERSEDED, None, False  # its message was replaced by a newer version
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


def best_effort(call: Callable[..., object], *args: object) -> bool:
    """Replies are best effort: the decision is already saved. True when Telegram took it."""
    try:
        call(*args)
    except Exception as error:  # one line: a Telegram error names no address or token (#244)
        log.warning("Telegram reply failed: %s", error)
        return False
    return True


def latest_message(stored: StoredDraft) -> int | None:
    """The Telegram message showing the draft's newest sent version: the one with buttons."""
    sent = [v.telegram_message_id for v in stored.versions if v.telegram_message_id]
    return sent[-1] if sent else None


def close_decided(
    client: TelegramClient, drafts: DraftRepository, chat_id: int, now: datetime | None = None
) -> int:
    """Show the outcome of drafts decided in the Inbox on their Telegram message (ADR 0022).

    Once per draft; a failed edit is retried on the next cycle.
    """
    closed = 0
    for stored in drafts.decided_unclosed():
        assert stored.draft.id is not None
        message_id = latest_message(stored)
        if message_id is not None:  # drafts sent before migration 0007 have none: nothing to edit
            text = f"{STATUS[stored.draft.status]} (dall'app)\n{summary(stored, drafts)}"
            if not best_effort(client.edit_message_text, chat_id, message_id, text):
                continue
            closed += 1
        drafts.mark_closed(stored.draft.id, now or datetime.now(UTC))
    return closed


def handle_callbacks(
    client: TelegramClient,
    inbound: InboundRepository,
    drafts: DraftRepository,
    catalog: Catalog,
    on_approved: Callable[[], object] = lambda: None,
) -> int:
    """Act on stored button presses; returns how many were handled."""
    handled = 0
    waiting = inbound.pending()
    for message in waiting:
        if message.kind != "callback" or message.id is None:
            continue
        update = parse_update(json.loads(message.raw))
        callback_id = update.callback_id if update else None
        match = _DATA.match(message.text or "")
        if match is None:
            answer, shown, approved = UNKNOWN, None, False
        elif _corrected_before(int(match[2]), message, waiting, inbound, drafts):
            # The user asked for a correction first: its new version comes with its own buttons.
            answer, shown, approved = SUPERSEDED, None, False
        else:
            version = int(match[3]) if match[3] else None
            answer, shown, approved = _decide(match[1], int(match[2]), version, drafts, catalog)
        if callback_id:
            best_effort(client.answer_callback_query, callback_id, answer)
        if shown is not None and message.message_id is not None:
            text = f"{STATUS[shown.draft.status]}\n{summary(shown, drafts)}"
            if best_effort(client.edit_message_text, message.chat_id, message.message_id, text):
                assert shown.draft.id is not None
                drafts.mark_closed(shown.draft.id, datetime.now(UTC))
        if approved:
            on_approved()  # the parser learns from what the user approved
        inbound.mark_processed(message.id, when=datetime.now(UTC))
        handled += 1
    return handled
