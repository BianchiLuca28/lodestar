"""Bot commands (design §7): /viaggio, /fine, /annulla, /stato, /aiuto.

Commands need no LLM, so they run before parsing and work while Ollama is off. They act at the
time the user sent them: a trip opened or closed late (PC off) still tags the right messages.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from lodestar.adapters.db.drafts_repo import CHAT_SOURCES, DraftRepository
from lodestar.adapters.db.inbound_repo import InboundRepository
from lodestar.adapters.db.tables import InboundMessage
from lodestar.adapters.db.trips_repo import TripRepository
from lodestar.adapters.telegram import TelegramClient, command_of
from lodestar.domain.digest import OrderDue
from lodestar.domain.rules import RuleStatus
from lodestar.domain.trips import ROME, parse_trip_args, trip_tag
from lodestar.jobs.digest import RULE_TITLES
from lodestar.jobs.digest import STATUS as RULE_STATUS
from lodestar.jobs.parse_inbound import PHOTO_KINDS
from lodestar.jobs.telegram_drafts import STATUS, best_effort, latest_message, summary

HELP = "\n".join(
    [
        "Scrivimi una spesa in italiano (es. «pizza 12 contanti»): ti mando la bozza con ✅/❌.",
        "Rispondi a una bozza per correggerla (es. «era contanti»).",
        "",
        "/viaggio <nome> [anno] [giorni] — apre un viaggio: le nuove spese avranno il suo tag"
        " (14 giorni se non indichi i giorni; ripetilo per prolungarlo)",
        "/fine — chiude il viaggio",
        "/annulla — annulla l'ultimo messaggio o rifiuta l'ultima bozza",
        "/stato — regole del piano, prossimo ordine P3 e viaggio attivo",
        "/aiuto — questo messaggio",
    ]
)
VIAGGIO_USAGE = (
    "Uso: /viaggio <nome> [anno] [giorni], es. /viaggio Zante, /viaggio Zante 5"
    " oppure /viaggio Parigi 2024"
)
NO_TRIP = "Nessun viaggio attivo"
NOTHING_TO_CANCEL = "Niente da annullare"
COMMAND_FAILED = "⚠️ Comando non riuscito: riprova tra poco o guarda l'app"
UNKNOWN = "Comando sconosciuto: /aiuto per la lista"
PLAN_UNAVAILABLE = "Stato del piano non disponibile: controlla Piano nell'app."
ALL_OK = "Tutte le regole sono in regola ✅"

log = logging.getLogger(__name__)

# The rules' statuses and the next P3 order as of now, as Piano computes them (#209).
PlanStatus = Callable[[], tuple[list[RuleStatus], OrderDue | None]]


def plan_lines(rules: list[RuleStatus], order: OrderDue | None) -> list[str]:
    """/stato's plan part: the rules not in order (warning or breach) and the next P3 order.
    Rules not evaluated are left out: they say data is missing, not that something is wrong."""
    wrong = [r for r in rules if r.status in ("warning", "breach")]
    lines = ["📋 Piano:"]
    if wrong:
        for rule in wrong:
            title = RULE_TITLES.get(rule.kind, rule.kind).format(subject=rule.subject or "")
            lines.append(f"- {title} {RULE_STATUS[rule.status]}")
    else:
        lines.append(ALL_OK)
    if order is not None:
        lines.append(f"Prossimo ordine P3 entro il {order.due:%d/%m/%Y}")
    return lines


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
    plan: PlanStatus | None = None

    def viaggio(self, args: str, sent_at: datetime) -> str:
        parsed = parse_trip_args(args)
        if parsed is None:
            return VIAGGIO_USAGE
        tag = trip_tag(parsed.name, sent_at, parsed.year)
        started = self.trips.start(tag, sent_at, parsed.days)
        until = _day(started.trip.expires_at)
        if started.extended:
            return f"🧳 Viaggio «{tag}» prolungato fino al {until}. /fine per chiuderlo."
        closed = f"🧳 Viaggio «{started.replaced.tag}» chiuso. " if started.replaced else ""
        return (
            f"{closed}🧳 Viaggio «{tag}» attivo fino al {until}:"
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
            and not m.edited  # an edit is not something sent: its message is
            and (
                (m.kind == "text" and m.text and command_of(m.text) is None)
                or (m.kind in PHOTO_KINDS and m.file_path)  # a receipt photo not read yet
            )
        ]
        if earlier and earlier[-1].id is not None:
            # The message and this command, in one transaction: run again, it cancels nothing more.
            self.inbound.mark_processed(earlier[-1].id, command.id or -1, when=self.now)
            what = earlier[-1].text if earlier[-1].kind == "text" else "foto dello scontrino"
            return f"🗑️ Messaggio annullato: «{what}»"
        pending = [d for d in self.drafts.by_status("pending") if d.draft.source in CHAT_SOURCES]
        if not pending:
            return NOTHING_TO_CANCEL
        newest = max(pending, key=lambda d: d.draft.id or 0)
        assert newest.draft.id is not None
        rejected = self.drafts.reject(newest.draft.id, handled_message_id=command.id)
        sent_in = latest_message(newest)
        if sent_in is not None:  # the message with the buttons shows the outcome, as after ❌
            text = f"{STATUS['rejected']}\n{summary(rejected, self.drafts)}"
            if best_effort(self.client.edit_message_text, command.chat_id, sent_in, text):
                self.drafts.mark_closed(newest.draft.id, self.now)
        return f"❌ Bozza #{newest.draft.id} rifiutata"

    def stato(self) -> str:
        trip = self.trips.current(self.now)
        line = f"🧳 Viaggio «{trip.tag}» attivo fino al {_day(trip.ends_at)}" if trip else NO_TRIP
        try:
            if self.plan is None:
                raise LookupError("no plan wired")
            plan = plan_lines(*self.plan())
        except Exception:  # the trip still answers; Piano shows the rest
            log.warning("/stato: the plan's state could not be computed", exc_info=True)
            plan = [PLAN_UNAVAILABLE]
        return "\n".join([*plan, line])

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
    plan: PlanStatus | None = None,
) -> int:
    """Run every pending command in the order sent; returns how many were handled."""
    bot = _Bot(client, inbound, drafts, trips, now or datetime.now(UTC), plan)
    handled = 0
    for message in inbound.pending():
        # An edited command is the edits job's: it was run as first sent (#254).
        command = (
            command_of(message.text) if message.kind == "text" and not message.edited else None
        )
        if command is None or message.id is None:
            continue
        try:
            reply = bot.answer(message, *command)
        except Exception as error:  # still handled: a command that fails once fails again (#252)
            log.warning("command %s failed: %r", command[0], error)
            reply = COMMAND_FAILED
        # Handled before the answer goes out: an app stopped in between never runs it twice. The
        # effects of /viaggio and /fine depend only on the send time, and /annulla saves its own
        # mark with what it cancels (#253).
        inbound.mark_processed(message.id, when=bot.now)
        best_effort(client.send_message, message.chat_id, reply)
        handled += 1
    return handled


def announce_expired(
    client: TelegramClient, trips: TripRepository, chat_id: int, now: datetime | None = None
) -> int:
    """Say when a trip ran out by itself (#82), once; a failed send is retried next cycle.

    Trips ended with /fine or replaced by another /viaggio were already answered.
    """
    now = now or datetime.now(UTC)
    announced = 0
    for trip in trips.expired_unannounced(now):
        assert trip.id is not None
        text = (
            f"🧳 Viaggio «{trip.tag}» terminato il {_day(trip.expires_at)}."
            " /viaggio per aprirne un altro."
        )
        if best_effort(client.send_message, chat_id, text):
            trips.mark_announced(trip.id, now)
            announced += 1
    return announced
