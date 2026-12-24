"""The two Telegram jobs (#262), so a slow message never delays a button press.

`telegram_tick`: polling (or the relay), button presses, edits, commands, trips running out,
replies to decided drafts and Inbox decisions shown in the chat. None of it needs the model.
`parse_tick`: messages and receipt photos read by the models, which can take minutes.
Both send new drafts with ✅/❌; a lock makes sure one draft is sent once."""

import threading
from collections.abc import Callable
from dataclasses import dataclass, field

from lodestar.adapters.db.drafts_repo import DraftRepository
from lodestar.adapters.db.inbound_repo import InboundRepository
from lodestar.adapters.db.trips_repo import TripRepository
from lodestar.adapters.telegram import TelegramClient
from lodestar.domain.ledger import Catalog
from lodestar.jobs.telegram_commands import PlanStatus, announce_expired, handle_commands
from lodestar.jobs.telegram_drafts import (
    answer_replies_to_decided,
    close_decided,
    handle_callbacks,
    notify_drafts,
)
from lodestar.jobs.telegram_edits import apply_edits


@dataclass
class TelegramJobs:
    client: TelegramClient
    inbound: InboundRepository
    drafts: DraftRepository
    trips: TripRepository
    user: int
    poll: Callable[[], object]  # Telegram or the relay into `inbound`
    catalog: Callable[[], Catalog]  # the current config's, read at each press
    on_approved: Callable[[], object]
    plan: PlanStatus | None
    parse: Callable[[], object]  # pending messages and photos into drafts
    _sending: threading.Lock = field(default_factory=threading.Lock)

    def telegram_tick(self) -> None:
        self.poll()
        # Button presses first: they need no model, so ✅/❌ work while Ollama is off or busy.
        handle_callbacks(self.client, self.inbound, self.drafts, self.catalog(),
                         on_approved=self.on_approved)  # fmt: skip
        apply_edits(self.client, self.inbound, self.drafts)  # edited messages (#254)
        handle_commands(self.client, self.inbound, self.drafts, self.trips, plan=self.plan)
        announce_expired(self.client, self.trips, self.user)  # a trip ran out by itself
        answer_replies_to_decided(self.client, self.inbound, self.drafts)
        with self._sending:
            close_decided(self.client, self.drafts, self.user)  # Inbox decisions in the chat
            notify_drafts(self.client, self.drafts, self.user)  # a send that failed, again

    def parse_tick(self) -> None:
        self.parse()
        with self._sending:
            notify_drafts(self.client, self.drafts, self.user)  # new drafts and versions
