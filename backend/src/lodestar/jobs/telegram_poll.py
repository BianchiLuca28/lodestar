"""Read the Telegram bot from the PC while Lodestar runs (design §7, ADR 0019).

Telegram keeps undelivered updates for 24 hours, so after a longer gap some messages may be
gone; the user is told once, on the first poll after the gap.
"""

import logging
from datetime import datetime, timedelta
from typing import Any

from lodestar.adapters.db.inbound_repo import InboundRepository
from lodestar.adapters.receipt_store import ReceiptStore
from lodestar.adapters.telegram import FileGone, ParsedUpdate, TelegramClient, parse_update

log = logging.getLogger(__name__)

RECEIVED = "📥 Ricevuto, lo elaboro a breve"
GAP_WARNING = (
    "⚠️ Lodestar è rimasto spento più di 24 ore: alcuni messaggi potrebbero essere andati persi."
)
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
    raises, so the caller doesn't confirm the update and it comes again. A file Telegram no
    longer has is kept as handled, with a note to the user (#243). Another user's update is
    skipped. `say_received`: the relay already answered "Ricevuto" itself (ADR 0035)."""
    update = parse_update(raw)
    if update is None or update.user_id != user_id:
        return False
    file_path, reply, done = None, RECEIVED if say_received else None, None
    if update.kind == "document" and not _is_image(update):
        reply = ONLY_PHOTOS
    elif _is_image(update) and photos is not None and update.file_id:
        try:
            file_path = photos.save(str(update.update_id), client.download_file(update.file_id))
        except FileGone:
            reply, done = FILE_GONE, now
    if not repo.add(update, raw, now, file_path, processed_at=done):
        return False
    if reply and update.kind != "callback":
        client.send_message(update.chat_id, reply)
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
) -> None:
    """The scheduled job: network errors are logged and retried on the next tick."""
    try:
        poll_once(client, repo, user_id, now, timeout=LONG_POLL_SECONDS, photos=photos)
    except Exception:
        log.exception("Telegram poll failed; retrying on the next tick")
