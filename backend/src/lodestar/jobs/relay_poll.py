"""Read Telegram through the relay while Lodestar runs (#243, ADR 0035).

Every 30 s: the waiting updates, oldest first, are kept like polled ones (photos downloaded
first), then acked so the relay forgets them. A failure stops before acking what wasn't kept,
so the relay sends it again; the 24-hour gap doesn't apply, the relay keeps updates 30 days.
"""

import logging
from datetime import datetime

from lodestar.adapters.db.inbound_repo import InboundRepository
from lodestar.adapters.outage import Outage
from lodestar.adapters.receipt_store import ReceiptStore
from lodestar.adapters.relay import RelayClient
from lodestar.adapters.telegram import TelegramClient
from lodestar.jobs.telegram_poll import FILE_GONE, store_update

__all__ = ["FILE_GONE", "relay_once", "safe_relay"]

log = logging.getLogger(__name__)


def relay_once(
    relay: RelayClient,
    telegram: TelegramClient,
    repo: InboundRepository,
    user_id: int,
    now: datetime,
    photos: ReceiptStore | None = None,
) -> int:
    """Keep the relay's waiting updates, then ack them; returns how many were new.

    A duplicate (an ack that was lost) is acked again but stored once. If keeping one fails,
    the ones before it are still acked and the error is raised."""
    done: list[int] = []
    stored = 0
    try:
        for raw in relay.inbound():
            if store_update(telegram, repo, raw, user_id, now, photos, say_received=False):
                stored += 1
            done.append(int(raw["update_id"]))
    finally:
        if done:
            relay.ack(done)
    repo.relay_read(now)
    return stored


def safe_relay(
    relay: RelayClient,
    telegram: TelegramClient,
    repo: InboundRepository,
    user_id: int,
    now: datetime,
    photos: ReceiptStore | None = None,
    outage: Outage | None = None,
) -> None:
    """The scheduled job: errors are recorded for the status, logged once and retried with a
    growing wait (#261)."""
    outage = outage or Outage("relay")
    if not outage.due(now):
        return
    try:
        relay_once(relay, telegram, repo, user_id, now, photos)
    except Exception as error:
        outage.failed(error, now, retry_after=getattr(error, "retry_after", None))
        repo.relay_failed(f"{type(error).__name__}: {error}")
        return
    outage.ok(now)
