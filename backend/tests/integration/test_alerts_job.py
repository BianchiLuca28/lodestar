"""Event alerts job (#173): each event sent once with a fake Telegram client, Italian text from
code, kinds switched off never sent, and the fake persona's events found end to end."""

from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal as D
from pathlib import Path

import pytest
from sqlalchemy import Engine

from lodestar.adapters.db.alerts_repo import SentAlertRepository
from lodestar.adapters.db.engine import make_engine, migrate
from lodestar.config.models import AlertsConfig
from lodestar.domain.alerts import Alert, CouponReceived, MaturitySoon, PlannedSoon, alerts
from lodestar.domain.digest import OrderDue
from lodestar.domain.rules import RuleStatus
from lodestar.jobs.alerts import alert_text, run_alerts, send_new

TODAY = date(2027, 1, 20)
NOW = datetime(2027, 1, 20, 9, tzinfo=UTC)


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    db = tmp_path / "lodestar.db"
    migrate(db)
    eng = make_engine(db)
    yield eng
    eng.dispose()


class Telegram:
    def __init__(self, fail: int = 0) -> None:
        self.sent: list[str] = []
        self.fail = fail

    def __call__(self, text: str) -> None:
        if self.fail:
            self.fail -= 1
            raise ConnectionError("telegram down")
        self.sent.append(text)


def _found() -> list[Alert]:
    rules = [RuleStatus("contributions", "breach",
                        figures={"expected": D("650.00"), "by_day": D(3)},
                        notes=("transferMissing",))]  # fmt: skip
    coupons = [CouponReceived(41, date(2027, 1, 15), D("26.25"), None)]
    return alerts(TODAY, rules, None, coupons, [], [])


def test_each_event_is_sent_once_even_after_a_restart(engine: Engine) -> None:
    telegram = Telegram()
    send_new(_found(), TODAY, NOW, SentAlertRepository(engine), telegram)
    send_new(_found(), TODAY, NOW, SentAlertRepository(engine), telegram)  # next hour, restart
    assert telegram.sent == [
        "🔔 Bonifico di € 650,00 non trovato: andava fatto entro il giorno 3",
        "🔔 Cedola ricevuta il 15/01/2027: € 26,25. Va nel prossimo ordine P3.",
    ]


def test_a_failed_send_is_retried_next_time(engine: Engine) -> None:
    telegram = Telegram(fail=1)
    first = send_new(_found(), TODAY, NOW, SentAlertRepository(engine), telegram)
    assert len(first) == 1  # the first failed, the second went out
    send_new(_found(), TODAY, NOW, SentAlertRepository(engine), telegram)
    assert len(telegram.sent) == 2 and len(SentAlertRepository(engine).texts()) == 2


def test_every_kind_has_its_italian_message() -> None:
    order = OrderDue(date(2027, 1, 31), "BTP-15NV32", "IT0005012346", D("2000"), D("1965.40"))
    rules = [
        RuleStatus("safety_valve", "warning", subject="Banca Aurora",
                   figures={"lowest": D("950.00"), "below": D("1200.00"),
                            "reduced:P3": D("175.00"), "reduced:P4": D("150.00")},
                   notes=("valveNextMonth",)),
        RuleStatus("quarterly_order", "warning", notes=("orderDue",),
                   dates={"due": date(2027, 1, 31)}),
        RuleStatus("p4_review_threshold", "warning", subject="P4", figures={"above": D("10000")}),
        RuleStatus("emergency_fund", "breach", subject="P2",
                   figures={"value": D("5764.80"), "needed": D("7683.24"),
                            "monthly_spending": D("1280.54"), "months": D(6)}),
    ]  # fmt: skip
    found = alerts(TODAY, rules, order, [], [MaturitySoon(3, "BTP-15FB27", date(2027, 2, 15))],
                   [PlannedSoon(7, "Assicurazione", D("640.00"), date(2027, 3, 1)),
                    PlannedSoon(9, "Bollo", D("120.00"), date(2027, 1, 10))])  # fmt: skip
    texts = [alert_text(a, TODAY) for a in found]

    assert texts == [
        "🔔 Valvola di sicurezza scattata: Saldo più basso del mese su Banca Aurora: € 950,00 · "
        "soglia € 1.200,00; Il mese prossimo versamenti ridotti: P3 € 175,00, P4 € 150,00",
        "🔔 Ordine trimestrale P3 da fare entro il 31/01/2027: BTP-15NV32 (IT0005012346), "
        "nominale € 2.000,00, costo stimato € 1.965,40. Ordine limite, cerca per ISIN.",
        "🔔 P4 ha superato la soglia di revisione di € 10.000,00: è il momento di decidere "
        "(vedi il piano). Nulla cambia da solo.",
        "🔔 Fondo emergenza ❌ fuori regola: P2: € 5.764,80 · servono € 7.683,24; 6 mesi di spesa "
        "media (€ 1.280,54 al mese)",
        "🔔 BTP-15FB27 scade il 15/02/2027 (tra 26 giorni): da reinvestire nello stesso paese, "
        "vedi Prossimo ordine P3 su Piano.",
        "🔔 Spesa prevista «Assicurazione» di € 640,00 il 01/03/2027.",
        "🔔 Spesa prevista «Bollo» di € 120,00: era prevista il 10/01/2027 ed è ancora da fare.",
    ]
    assert not any("P4: €" in t for t in texts)  # never P4's value


def test_the_fake_persona_gets_its_events_once_and_switched_off_kinds_never() -> None:
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel

    from lodestar.ai.evals.plan import eval_app

    with eval_app(GenericFakeChatModel(messages=iter([]))) as (app, _client, _log):
        config, eng = app.state.config, app.state.engine
        now = datetime(2026, 11, 1, 8, tzinfo=UTC)
        telegram = Telegram()
        sent = run_alerts(config, eng, now, telegram)
        assert sent == telegram.sent and sent  # the fake persona has events to announce
        assert any("BTP-15NV26" in t and "scade il 15/11/2026" in t for t in sent)
        assert run_alerts(config, eng, now, telegram) == []  # once only

        switched = AlertsConfig(rule_breach=False, maturity=False)
        settings = config.settings.model_copy(update={"alerts": switched})
        off = config.model_copy(update={"settings": settings})
        later = datetime(2026, 12, 8, 8, tzinfo=UTC)
        quiet = Telegram()
        run_alerts(off, eng, later, quiet)
        assert not any("fuori regola" in t or " scade il " in t for t in quiet.sent)


def test_alerts_wait_for_the_quiet_hours_to_end() -> None:
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel

    from lodestar.ai.evals.plan import eval_app

    with eval_app(GenericFakeChatModel(messages=iter([]))) as (app, _client, _log):
        config, eng = app.state.config, app.state.engine
        assert config.settings.notifications.quiet_hours == ["22:00", "08:00"]  # the persona's
        telegram = Telegram()
        night = datetime(2026, 11, 1, 6, 30, tzinfo=UTC)  # 07:30 in Rome: quiet
        assert run_alerts(config, eng, night, telegram) == [] and telegram.sent == []
        morning = datetime(2026, 11, 1, 7, 0, tzinfo=UTC)  # 08:00 in Rome
        assert run_alerts(config, eng, morning, telegram) != []
