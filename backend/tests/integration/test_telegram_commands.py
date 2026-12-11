"""Bot commands and trip mode (design §7, issue #52)."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from lodestar.adapters.db.drafts_repo import DraftRepository
from lodestar.adapters.db.inbound_repo import InboundRepository
from lodestar.adapters.db.trips_repo import TripRepository
from lodestar.adapters.telegram import Buttons, parse_update
from lodestar.ai.graphs.parse_message import ParseContext
from lodestar.config.loader import load_config
from lodestar.domain.digest import OrderDue
from lodestar.domain.rules import RuleStatus
from lodestar.jobs.parse_inbound import parse_pending
from lodestar.jobs.telegram_commands import (
    PlanStatus,
    announce_expired,
    handle_commands,
    plan_lines,
)
from lodestar.jobs.telegram_drafts import notify_drafts

EXAMPLE = Path(__file__).parents[3] / "config.example"
USER = 42
MONDAY = datetime(2026, 8, 10, 9, 0, tzinfo=UTC)


class FakeClient:
    def __init__(self, fail_sends: int = 0) -> None:
        self.sent: list[tuple[int, str, Buttons | None]] = []
        self.edited: list[tuple[int, int, str]] = []
        self.fail_sends = fail_sends

    def get_updates(self, offset: int | None, timeout: int) -> list[dict[str, Any]]:
        return []

    def send_message(self, chat_id: int, text: str, buttons: Buttons | None = None) -> int:
        if self.fail_sends:
            self.fail_sends -= 1
            raise ConnectionError("telegram is down")
        self.sent.append((chat_id, text, buttons))
        return 500 + len(self.sent)

    def edit_message_text(self, chat_id: int, message_id: int, text: str) -> None:
        self.edited.append((chat_id, message_id, text))

    def answer_callback_query(self, callback_id: str, text: str) -> None:
        pass

    def replies(self) -> list[str]:
        return [text for _, text, _ in self.sent]


def answer(**kw: Any) -> str:
    line = {
        "date_text": None,
        "amount": "10.00",
        "from_account": "Banca Aurora",
        "to_account": None,
        "category": "🍝 Ristoranti",
        "subcategory": "Pizzeria",
        "note": "pizza",
        "tag": None,
    }
    return json.dumps({"lines": [line | kw]})


class Recording(GenericFakeChatModel):
    systems: list[str] = []

    def invoke(self, input: Any, *args: Any, **kwargs: Any) -> Any:  # noqa: A002
        self.systems.append(str(list(input)[0].content))
        return super().invoke(input, *args, **kwargs)


def model(*answers: str) -> Recording:
    return Recording(messages=iter([AIMessage(content=a) for a in answers]), systems=[])


@pytest.fixture
def ctx() -> ParseContext:
    return ParseContext.from_config(load_config(EXAMPLE))


@pytest.fixture
def inbound(app: FastAPI) -> InboundRepository:
    return InboundRepository(app.state.engine)


@pytest.fixture
def drafts(app: FastAPI) -> DraftRepository:
    return DraftRepository(app.state.engine)


@pytest.fixture
def trips(app: FastAPI) -> TripRepository:
    return TripRepository(app.state.engine)


class Chat:
    """The user's side of the chat: each message one minute after the previous one."""

    def __init__(self, inbound: InboundRepository, start: datetime = MONDAY) -> None:
        self.inbound, self.at, self.next_id = inbound, start, 1

    def say(self, text: str, after: timedelta = timedelta(minutes=1)) -> None:
        self.at += after
        message = {
            "message_id": self.next_id,
            "from": {"id": USER},
            "chat": {"id": USER},
            "date": int(self.at.timestamp()),
            "text": text,
        }
        raw = {"update_id": self.next_id, "message": message}
        parsed = parse_update(raw)
        assert parsed is not None
        self.inbound.add(parsed, raw, parsed.sent_at)
        self.next_id += 1


def run(
    client: FakeClient,
    inbound: InboundRepository,
    drafts: DraftRepository,
    trips: TripRepository,
    now: datetime | None = None,
    plan: PlanStatus | None = None,
) -> int:
    when = now or MONDAY + timedelta(days=1)
    return handle_commands(client, inbound, drafts, trips, when, plan=plan)


def test_viaggio_starts_a_trip_and_says_until_when(
    inbound: InboundRepository, drafts: DraftRepository, trips: TripRepository
) -> None:
    chat, client = Chat(inbound), FakeClient()
    chat.say("/viaggio Zante")
    assert run(client, inbound, drafts, trips) == 1
    [reply] = client.replies()
    assert "«Vacanza Zante - 2026»" in reply and "24/08/2026" in reply and "/fine" in reply
    assert trips.tag_at(MONDAY + timedelta(days=13)) == "Vacanza Zante - 2026"
    assert trips.tag_at(MONDAY + timedelta(days=15)) is None
    assert inbound.pending() == []


def test_viaggio_with_days_and_without_a_name(
    inbound: InboundRepository, drafts: DraftRepository, trips: TripRepository
) -> None:
    chat, client = Chat(inbound), FakeClient()
    chat.say("/viaggio")
    chat.say("/viaggio@LodestarBot Costa Azzurra 5")
    run(client, inbound, drafts, trips)
    usage, started = client.replies()
    assert "/viaggio <nome>" in usage
    assert "«Vacanza Costa Azzurra - 2026»" in started and "15/08/2026" in started


def test_fine_ends_the_trip(
    inbound: InboundRepository, drafts: DraftRepository, trips: TripRepository
) -> None:
    chat, client = Chat(inbound), FakeClient()
    chat.say("/fine")
    chat.say("/viaggio Zante")
    chat.say("/fine", after=timedelta(days=3))
    run(client, inbound, drafts, trips)
    nothing, _, ended = client.replies()
    assert "Nessun viaggio attivo" in nothing
    assert "«Vacanza Zante - 2026» chiuso" in ended
    assert trips.tag_at(MONDAY + timedelta(days=4)) is None


def test_messages_sent_during_a_trip_get_its_tag_even_when_parsed_later(
    ctx: ParseContext,
    inbound: InboundRepository,
    drafts: DraftRepository,
    trips: TripRepository,
) -> None:
    chat, client = Chat(inbound), FakeClient()
    chat.say("pizza 10")  # before the trip
    chat.say("/viaggio Zante")
    chat.say("gyros 10")  # during
    chat.say("/fine", after=timedelta(days=2))
    chat.say("kebab 10")  # after
    run(client, inbound, drafts, trips)  # the PC was off: everything is read at once

    fake = model(answer(), answer(tag="Vacanza Zante - 2026"), answer())
    assert parse_pending(fake, ctx, inbound, drafts, trip_tag_at=trips.tag_at) == 3

    before, during, after = fake.systems
    assert 'set tag "Vacanza Zante - 2026"' in during
    assert "No trip is active" in before and "No trip is active" in after


def test_commands_are_never_parsed(
    ctx: ParseContext, inbound: InboundRepository, drafts: DraftRepository
) -> None:
    Chat(inbound).say("/aiuto")
    assert parse_pending(model(), ctx, inbound, drafts) == 0  # left to the command job
    assert drafts.by_status(None) == []


def test_aiuto_start_stato_and_unknown_commands(
    inbound: InboundRepository, drafts: DraftRepository, trips: TripRepository
) -> None:
    chat, client = Chat(inbound), FakeClient()
    chat.say("/aiuto")
    chat.say("/start")
    chat.say("/stato")
    chat.say("/viaggio Zante")
    chat.say("/stato")
    chat.say("/boh")
    run(client, inbound, drafts, trips)
    aiuto, start, stato, _, stato_in_trip, unknown = client.replies()
    for command in ("/viaggio", "/fine", "/annulla", "/stato", "/aiuto"):
        assert command in aiuto
    assert start == aiuto
    assert "Nessun viaggio attivo" in stato and "v0.5" not in stato
    assert "Stato del piano non disponibile" in stato  # no plan wired: the trip still answers
    assert "«Vacanza Zante - 2026»" in stato_in_trip
    assert "Comando sconosciuto" in unknown and "/aiuto" in unknown
    assert inbound.pending() == []


def test_annulla_drops_the_last_message_not_yet_parsed(
    ctx: ParseContext,
    inbound: InboundRepository,
    drafts: DraftRepository,
    trips: TripRepository,
) -> None:
    chat, client = Chat(inbound), FakeClient()
    chat.say("caffè 2")
    chat.say("pizza 10")
    chat.say("/annulla")
    run(client, inbound, drafts, trips)
    assert client.replies() == ["🗑️ Messaggio annullato: «pizza 10»"]
    [left] = inbound.pending()
    assert left.text == "caffè 2"


def test_annulla_rejects_the_newest_pending_draft(
    ctx: ParseContext,
    inbound: InboundRepository,
    drafts: DraftRepository,
    trips: TripRepository,
) -> None:
    chat, client = Chat(inbound), FakeClient()
    chat.say("caffè 2")
    chat.say("pizza 10")
    parse_pending(model(answer(amount="2.00"), answer()), ctx, inbound, drafts)
    notify_drafts(client, drafts, USER)  # pizza is message 502
    chat.say("/annulla")
    run(client, inbound, drafts, trips)

    coffee, pizza = sorted(drafts.by_status(None), key=lambda d: d.draft.id or 0)
    assert coffee.draft.status == "pending" and pizza.draft.status == "rejected"
    assert client.replies()[-1] == f"❌ Bozza #{pizza.draft.id} rifiutata"
    [(_, message_id, text)] = client.edited
    assert message_id == 502 and text.startswith("❌ Rifiutata")


def test_annulla_with_nothing_to_cancel(
    inbound: InboundRepository, drafts: DraftRepository, trips: TripRepository
) -> None:
    chat, client = Chat(inbound), FakeClient()
    chat.say("/annulla")
    run(client, inbound, drafts, trips)
    assert client.replies() == ["Niente da annullare"]


def test_the_trip_end_date_is_the_rome_day(
    inbound: InboundRepository, drafts: DraftRepository, trips: TripRepository
) -> None:
    late = datetime(2026, 8, 9, 22, 30, tzinfo=UTC)  # 00:30 on 10/08 in Rome
    chat, client = Chat(inbound, start=late - timedelta(minutes=1)), FakeClient()
    chat.say("/viaggio Zante 1")
    run(client, inbound, drafts, trips)
    assert "11/08/2026" in client.replies()[0]  # one day after the Rome start day


def test_a_year_after_the_name_is_the_tag_s_year(
    inbound: InboundRepository, drafts: DraftRepository, trips: TripRepository
) -> None:
    chat, client = Chat(inbound), FakeClient()
    chat.say("/viaggio Parigi - 2024 3")
    chat.say("/viaggio ---")
    run(client, inbound, drafts, trips)
    started, refused = client.replies()
    assert "«Vacanza Parigi - 2024»" in started and "13/08/2026" in started
    assert "/viaggio <nome>" in refused


def test_another_trip_replaces_the_active_one_and_says_so(
    inbound: InboundRepository, drafts: DraftRepository, trips: TripRepository
) -> None:
    chat, client = Chat(inbound), FakeClient()
    chat.say("/viaggio Atene")
    chat.say("/viaggio Creta")
    run(client, inbound, drafts, trips)
    replaced = client.replies()[-1]
    assert replaced.startswith("🧳 Viaggio «Vacanza Atene - 2026» chiuso.")
    assert "«Vacanza Creta - 2026» attivo fino al" in replaced


def test_the_same_trip_again_is_extended(
    inbound: InboundRepository, drafts: DraftRepository, trips: TripRepository
) -> None:
    chat, client = Chat(inbound), FakeClient()
    chat.say("/viaggio Zante")
    chat.say("/viaggio Zante 7", after=timedelta(days=10))
    run(client, inbound, drafts, trips)
    extended = client.replies()[-1]
    assert "«Vacanza Zante - 2026» prolungato fino al 27/08/2026" in extended
    assert len(trips.all()) == 1


def test_a_trip_that_expires_is_announced_once(
    inbound: InboundRepository, drafts: DraftRepository, trips: TripRepository
) -> None:
    chat, client = Chat(inbound), FakeClient()
    chat.say("/viaggio Zante 2")
    run(client, inbound, drafts, trips)
    assert announce_expired(client, trips, USER, MONDAY + timedelta(days=1)) == 0  # still on

    week_later = MONDAY + timedelta(days=7)  # the PC was off when it expired
    assert announce_expired(client, trips, USER, week_later) == 1
    assert client.replies()[-1] == (
        "🧳 Viaggio «Vacanza Zante - 2026» terminato il 12/08/2026. /viaggio per aprirne un altro."
    )
    assert announce_expired(client, trips, USER, week_later) == 0


def test_a_failed_announcement_is_retried(
    inbound: InboundRepository, drafts: DraftRepository, trips: TripRepository
) -> None:
    Chat(inbound).say("/viaggio Zante 2")
    run(FakeClient(), inbound, drafts, trips)
    client = FakeClient(fail_sends=1)
    later = MONDAY + timedelta(days=3)
    assert announce_expired(client, trips, USER, later) == 0
    assert announce_expired(client, trips, USER, later) == 1


def test_trips_ended_or_replaced_are_not_announced(
    inbound: InboundRepository, drafts: DraftRepository, trips: TripRepository
) -> None:
    chat, client = Chat(inbound), FakeClient()
    chat.say("/viaggio Atene 2")
    chat.say("/viaggio Creta 2")  # replaces Atene
    chat.say("/fine")  # ends Creta
    run(client, inbound, drafts, trips)
    assert announce_expired(client, trips, USER, MONDAY + timedelta(days=10)) == 0


def test_stato_lists_the_rules_not_in_order_and_the_next_p3_order(
    inbound: InboundRepository, drafts: DraftRepository, trips: TripRepository
) -> None:
    """Code computes the plan's state (#209): no model, so it answers while Ollama is off."""
    rules = [
        RuleStatus("discretionary_cap", "breach"),
        RuleStatus("savings_rate", "ok"),
        RuleStatus("emergency_fund", "not_evaluated", reason="notCheckedYet"),
        RuleStatus("p1_range", "warning", subject="Banca Aurora"),
    ]
    order = OrderDue(datetime(2027, 1, 31).date(), "BTP 2031", None, Decimal(0), Decimal(0))
    chat, client = Chat(inbound), FakeClient()
    chat.say("/stato")
    run(client, inbound, drafts, trips, plan=lambda: (rules, order))
    (stato,) = client.replies()
    assert "Tetto spese discrezionali ❌ fuori regola" in stato
    assert "Liquidità su Banca Aurora ⚠️ attenzione" in stato
    assert "Tasso di risparmio" not in stato and "Fondo emergenza" not in stato
    assert "Prossimo ordine P3 entro il 31/01/2027" in stato
    assert "Nessun viaggio attivo" in stato

    chat.say("/stato")
    ok = [RuleStatus("savings_rate", "ok")]
    run(client, inbound, drafts, trips, plan=lambda: (ok, None))
    assert "Tutte le regole sono in regola ✅" in client.replies()[-1]
    assert "Prossimo ordine" not in client.replies()[-1]


def test_stato_still_answers_when_the_plan_cannot_be_computed(
    inbound: InboundRepository, drafts: DraftRepository, trips: TripRepository
) -> None:
    def broken() -> tuple[list[RuleStatus], OrderDue | None]:
        raise RuntimeError("config")

    Chat(inbound).say("/stato")
    client = FakeClient()
    run(client, inbound, drafts, trips, plan=broken)
    (stato,) = client.replies()
    assert "Stato del piano non disponibile" in stato and "Nessun viaggio attivo" in stato


def test_the_app_computes_stato_from_its_rules(app: FastAPI) -> None:
    from lodestar.main import plan_status

    rules, _ = plan_status(app)
    assert {r.kind for r in rules} == {r.kind for r in app.state.config.rules}
    assert plan_lines(rules, None)[0] == "📋 Piano:"
