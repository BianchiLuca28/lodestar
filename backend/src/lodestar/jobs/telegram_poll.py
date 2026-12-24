"""Read the Telegram bot from the PC while Lodestar runs (design §7, ADR 0019).

Telegram keeps undelivered updates for 24 hours, so after a longer gap some messages may be
gone; the user is told once, on the first poll after the gap.
"""

import logging
from datetime import datetime, timedelta
from typing import Any

import httpx

from lodestar.adapters.db.inbound_repo import InboundRepository
from lodestar.adapters.outage import Outage
from lodestar.adapters.receipt_store import ReceiptStore
from lodestar.adapters.telegram import (
    FileGone,
    ParsedUpdate,
    TelegramClient,
    TelegramError,
    parse_update,
)

log = logging.getLogger(__name__)

RECEIVED = "📥 Ricevuto, lo elaboro a breve"
GAP_WARNING = (
    "⚠️ Lodestar è rimasto spento più di 24 ore: alcuni messaggi potrebbero essere andati persi."
)
ONLY_READABLE = "🤷 Leggo solo testo, foto e PDF: scrivimi la spesa a parole."
ONLY_PHOTOS = "📄 Leggo solo foto e PDF di scontrini, fatture e bollette."
TELEGRAM_RETENTION = timedelta(hours=24)
LONG_POLL_SECONDS = 25


def gap_exceeded(last_poll: datetime | None, now: datetime) -> bool:
    return last_poll is not None and now - last_poll > TELEGRAM_RETENTION


def _is_image(update: ParsedUpdate) -> bool:
    """A photo, or a file the reader reads: an image or a PDF (#157)."""
    mime = update.mime or ""
    return update.kind in ("photo", "document") and (
        mime.startswith("image/") or mime == "application/pdf"
    )


FILE_GONE = "📷 Questa foto non è più disponibile su Telegram: rimandala se vuoi registrarla."
CANT_DOWNLOAD = "📷 Non riesco a scaricare questa foto da Telegram: rimandala se vuoi registrarla."


def _no_answer(error: Exception) -> bool:
    """The network, not the file: every update waits, and no try is counted (#252)."""
    if isinstance(error, TelegramError):
        return error.status is None
    return isinstance(error, httpx.TransportError | ConnectionError)


def store_update(
    client: TelegramClient,
    repo: InboundRepository,
    raw: dict[str, Any],
    user_id: int,
    now: datetime,
    photos: ReceiptStore | None,
    say_received: bool = True,
) -> bool:
    """Keep one update the way polling and the relay both do; True when it was new.

    A photo, or an image sent as a file, is downloaded and kept first (#141): a failed download
    raises, so the caller doesn't confirm the update and it comes again; after a few failures
    that aren't the network, it is kept as handled with a note (#252). A file Telegram no
    longer has is kept as handled, with a note to the user (#243). Another user's update is
    skipped. A sticker, a voice note and the like are kept as handled and answered once; an edit
    is kept without an answer, for the edits job (#254). `say_received`: the relay already
    answered "Ricevuto" itself (ADR 0035)."""
    update = parse_update(raw)
    if update is None or update.user_id != user_id:
        return False
    file_path, reply, done = None, RECEIVED if say_received else None, None
    if update.media is not None:  # a sticker, a voice note…: answered once, nothing to read
        reply, done = ONLY_READABLE, now
    elif update.edited:  # applied to its message by the edits job, which answers if needed
        reply = None
    elif update.kind == "document" and not _is_image(update):
        reply = ONLY_PHOTOS
    elif _is_image(update) and photos is not None and update.file_id:
        try:
            file_path = photos.save(str(update.update_id), client.download_file(update.file_id))
        except FileGone:
            reply, done = FILE_GONE, now
        except Exception as error:
            # Raised again so the update isn't confirmed and comes back, unless it keeps failing:
            # then it is kept as handled, so the updates behind it go on (#252).
            if _no_answer(error) or not repo.download_failed(update.update_id):
                raise
            log.warning("giving up downloading update %s: %s", update.update_id, error)
            reply, done = CANT_DOWNLOAD, now
        else:
            repo.downloaded(update.update_id)
    if not repo.add(update, raw, now, file_path, processed_at=done):
        return False
    if reply and update.kind != "callback":
        sent_as = client.send_message(update.chat_id, reply)
        if reply == RECEIVED:  # a reply to this "Ricevuto" finds the message (#255)
            repo.acknowledged(update.update_id, sent_as)
    return True


def poll_once(
    client: TelegramClient,
    repo: InboundRepository,
    user_id: int,
    now: datetime,
    timeout: int = 0,
    photos: ReceiptStore | None = None,
) -> int:
    """Fetch new updates, keep the user's, reply to each; returns how many were stored.

    If a download fails the poll stops before confirming the update, so Telegram sends it
    again."""
    warn = gap_exceeded(repo.last_poll_at(), now)
    stored = 0
    for raw in client.get_updates(repo.next_offset(), timeout):
        if store_update(client, repo, raw, user_id, now, photos):
            stored += 1
        repo.mark_seen(int(raw["update_id"]))
    if warn:
        client.send_message(user_id, GAP_WARNING)
    repo.set_last_poll_at(now)
    return stored


def safe_poll(
    client: TelegramClient,
    repo: InboundRepository,
    user_id: int,
    now: datetime,
    photos: ReceiptStore | None = None,
    outage: Outage | None = None,
) -> None:
    """The scheduled job: an error is logged once and retried with a growing wait (#261);
    a 429 waits as long as Telegram asks."""
    outage = outage or Outage("telegram_api")
    if not outage.due(now):
        return
    try:
        poll_once(client, repo, user_id, now, timeout=LONG_POLL_SECONDS, photos=photos)
    except Exception as error:
        outage.failed(error, now, retry_after=getattr(error, "retry_after", None))
        return
    outage.ok(now)
