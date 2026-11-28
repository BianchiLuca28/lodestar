"""Bot commands (design §7): /viaggio, /fine, /annulla, /stato, /aiuto.

Commands need no LLM, so they run before parsing and work while Ollama is off. They act at the
time the user sent them: a trip opened or closed late (PC off) still tags the right messages.
"""

from dataclasses import dataclass
from datetime import UTC, datetime

from lodestar.adapters.db.drafts_repo import DraftRepository
from lodestar.adapters.db.inbound_repo import InboundRepository
from lodestar.adapters.db.tables import InboundMessage
from lodestar.adapters.db.trips_repo import TripRepository
from lodestar.adapters.telegram import TelegramClient, command_of
from lodestar.domain.trips import ROME, parse_trip_args, trip_tag
from lodestar.jobs.parse_inbound import PARSED_KINDS
from lodestar.jobs.telegram_drafts import STATUS, best_effort, latest_message, summary

HELP = "\n".join(
    [
        "Scrivimi una spesa in italiano (es. «pizza 12 contanti»): ti mando la bozza con ✅/❌.",
        "Rispondi a una bozza per correggerla (es. «era contanti»).",
        "",
        "/viaggio <nome> [giorni] — apre un viaggio: le nuove spese avranno il suo tag"
        " (14 giorni se non indichi i giorni)",
        "/fine — chiude il viaggio",
        "/annulla — annulla l'ultimo messaggio o rifiuta l'ultima bozza",
        "/stato — riepilogo",
        "/aiuto — questo messaggio",
    ]
)
VIAGGIO_USAGE = "Uso: /viaggio <nome> [giorni], es. /viaggio Zante oppure /viaggio Zante 5"
NO_TRIP = "Nessun viaggio attivo"
NOTHING_TO_CANCEL = "Niente da annullare"
UNKNOWN = "Comando sconosciuto: /aiuto per la lista"
STATO = "Il riepilogo del piano arriva con la v0.5."


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _day(when: datetime) -> str:
    return when.astimezone(ROME).strftime("%d/%m/%Y")


@dataclass(frozen=True)
class _Bot:
    client: TelegramClient
    inbound: InboundRepository
    drafts: DraftRepository
    trips: TripRepository
    now: datetime

    def viaggio(self, args: str, sent_at: datetime) -> str:
        parsed = parse_trip_args(args)
        if parsed is None:
            return VIAGGIO_USAGE
        trip = self.trips.start(trip_tag(parsed.name, sent_at), sent_at, parsed.days)
        return (
            f"🧳 Viaggio «{trip.tag}» attivo fino al {_day(trip.expires_at)}:"
            " le nuove spese avranno questo tag. /fine per chiuderlo."
        )

    def fine(self, sent_at: datetime) -> str:
        trip = self.trips.end(sent_at)
        return f"🧳 Viaggio «{trip.tag}» chiuso" if trip else NO_TRIP

    def annulla(self, command: InboundMessage) -> str:
        """Cancel the last thing sent: a message not parsed yet, else the newest pending draft.

        Commands run before parsing, so "pizza 10" then /annulla finds "pizza 10" unparsed.
        """
        earlier = [
            m
            for m in self.inbound.pending()
            if m.telegram_update_id < command.telegram_update_id
            and m.kind in PARSED_KINDS
            and m.text
            and command_of(m.text) is None
        ]
        if earlier and earlier[-1].id is not None:
            self.inbound.mark_processed(earlier[-1].id, self.now)
            return f"🗑️ Messaggio annullato: «{earlier[-1].text}»"
        pending = [d for d in self.drafts.by_status("pending") if d.draft.source == "telegram"]
        if not pending:
            return NOTHING_TO_CANCEL
        newest = max(pending, key=lambda d: d.draft.id or 0)
        assert newest.draft.id is not None
        rejected = self.drafts.reject(newest.draft.id)
        sent_in = latest_message(newest)
        if sent_in is not None:  # the message with the buttons shows the outcome, as after ❌
            text = f"{STATUS['rejected']}\n{summary(rejected, self.drafts)}"
            if best_effort(self.client.edit_message_text, command.chat_id, sent_in, text):
                self.drafts.mark_closed(newest.draft.id, self.now)
        return f"❌ Bozza #{newest.draft.id} rifiutata"

    def stato(self) -> str:
        trip = self.trips.current(self.now)
        line = f"🧳 Viaggio «{trip.tag}» attivo fino al {_day(trip.ends_at)}" if trip else NO_TRIP
        return f"{STATO}\n{line}"

    def answer(self, command: InboundMessage, name: str, args: str) -> str:
        sent_at = _utc(command.sent_at)
        match name:
            case "viaggio":
                return self.viaggio(args, sent_at)
            case "fine":
                return self.fine(sent_at)
            case "annulla":
                return self.annulla(command)
            case "stato":
                return self.stato()
            case "aiuto" | "start" | "help":
                return HELP
            case _:
                return UNKNOWN


def handle_commands(
    client: TelegramClient,
    inbound: InboundRepository,
    drafts: DraftRepository,
    trips: TripRepository,
    now: datetime | None = None,
) -> int:
    """Run every pending command in the order sent; returns how many were handled."""
    bot = _Bot(client, inbound, drafts, trips, now or datetime.now(UTC))
    handled = 0
    for message in inbound.pending():
        command = command_of(message.text) if message.kind == "text" else None
        if command is None or message.id is None:
            continue
        best_effort(client.send_message, message.chat_id, bot.answer(message, *command))
        inbound.mark_processed(message.id, bot.now)
        handled += 1
    return handled
