"""The monthly digest job (#172): built and sent once per month, resumed after downtime, explained
by the plan agent when the model answers, and built from the fake persona's data."""

from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal as D
from pathlib import Path
from typing import Any

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from sqlalchemy import Engine

from lodestar.adapters.db.digests_repo import DigestRepository
from lodestar.adapters.db.engine import make_engine, migrate
from lodestar.domain.digest import Digest, build_digest
from lodestar.domain.rules import RuleStatus
from lodestar.jobs.digest import build_from_db, digest_if_due, digest_text, run_monthly_digest

DISCLAIMER = "Non è una consulenza finanziaria personalizzata."


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    db = tmp_path / "lodestar.db"
    migrate(db)
    eng = make_engine(db)
    yield eng
    eng.dispose()


def _digest(today: date) -> Digest:
    cap = RuleStatus(
        "discretionary_cap", "ok", figures={"spent": D("320.00"), "limit": D("550.00")}
    )
    return build_digest(today, [cap], [], D("15234.50"), [])


class Sent:
    def __init__(self, fail: int = 0) -> None:
        self.texts: list[str] = []
        self.fail = fail

    def __call__(self, text: str) -> None:
        if self.fail:
            self.fail -= 1
            raise ConnectionError("telegram down")
        self.texts.append(text)


def _run(engine: Engine, today: date, send: Sent | None, explain: Any = lambda f: None) -> Any:
    now = datetime(today.year, today.month, today.day, 9, tzinfo=UTC)
    repo = DigestRepository(engine)
    return digest_if_due(today, now, repo, _digest, explain, DISCLAIMER, send, sleep=lambda s: None)


def test_sent_once_per_month_even_after_a_restart(engine: Engine) -> None:
    sent = Sent()
    _run(engine, date(2027, 2, 1), sent)
    _run(engine, date(2027, 2, 1), sent)  # the next hourly run
    _run(engine, date(2027, 2, 14), sent)  # a restart later in the month: a new repository
    assert len(sent.texts) == 1 and sent.texts[0].startswith("📊 Riepilogo di febbraio 2027")
    _run(engine, date(2027, 3, 1), sent)
    assert len(sent.texts) == 2 and "marzo 2027" in sent.texts[1]


def test_after_downtime_the_month_is_sent_on_the_first_start(engine: Engine) -> None:
    sent = Sent()
    _run(engine, date(2027, 1, 1), sent)
    _run(engine, date(2027, 3, 17), sent)  # off for all of February
    assert len(sent.texts) == 2 and "marzo 2027" in sent.texts[1]  # no stale February digest
    assert DigestRepository(engine).get("2027-02") is None


def test_a_failed_send_is_retried_and_sent_once(engine: Engine) -> None:
    sent = Sent(fail=1)
    stored = _run(engine, date(2027, 2, 1), sent)
    assert stored.sent_at is None and sent.texts == []
    stored = _run(engine, date(2027, 2, 1), sent)
    assert stored.sent_at is not None and len(sent.texts) == 1


def test_with_telegram_off_it_is_built_and_kept_but_never_sent(engine: Engine) -> None:
    stored = _run(engine, date(2027, 2, 1), None)
    assert stored.sent_at is None and DigestRepository(engine).latest() == stored


def test_the_explanation_goes_before_the_disclaimer_and_a_down_model_leaves_it_out(
    engine: Engine,
) -> None:
    explained = _run(engine, date(2027, 2, 1), Sent(), explain=lambda f: "Gennaio è andato bene.")
    assert explained.text.endswith(f"💬 Gennaio è andato bene.\n\n{DISCLAIMER}")

    def down(facts: str) -> str:
        raise ConnectionError("ollama down")

    plain = _run(engine, date(2027, 3, 1), Sent(), explain=down)
    assert "💬" not in plain.text and plain.text.endswith(DISCLAIMER)
    assert "5. Spese discrezionali di febbraio: € 320,00 su € 550,00" in plain.text


def test_the_text_says_a_missing_number_is_missing() -> None:
    text = digest_text(build_digest(date(2027, 2, 1), [], [], D(0), []))
    assert "1. Liquidità: non disponibile" in text
    assert "2. Versamenti di gennaio: bonifico non disponibile" in text
    assert "Tutte le regole sono in regola" in text and "- Niente in scadenza" in text


class Scripted(GenericFakeChatModel):
    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        return self


def test_built_from_the_fake_persona_and_explained_by_the_agent() -> None:
    from lodestar.ai.evals.plan import eval_app

    with eval_app(Scripted(messages=iter([]))) as (app, _client, _log):
        config, eng = app.state.config, app.state.engine
        text = digest_text(build_from_db(config, eng, date(2026, 11, 1)))

        assert text.startswith("📊 Riepilogo di novembre 2026")
        assert "1. Liquidità su Banca Aurora: €" in text
        assert "2. Versamenti di ottobre: bonifico" in text and "piano di accumulo" in text
        assert "3. Patrimonio netto: €" in text and "4. P3: €" in text
        assert "5. Spese discrezionali di ottobre: €" in text
        assert "previsti dalla traiettoria (€ " in text and " sopra) ✅" in text
        assert "Scadenza BTP" in text  # the fake BTP maturing on 15/11/2026
        assert "Gennaio: rivedi" not in text

        # The agent explains with a figure copied from the digest: grounded, so kept.
        figure = text.split("3. Patrimonio netto: ")[1].split("\n")[0]
        chat = Scripted(messages=iter([AIMessage(f"Il patrimonio netto è {figure}.")]))
        sent: list[str] = []
        now = datetime(2026, 11, 1, 8, tzinfo=UTC)
        stored = run_monthly_digest(config, eng, chat, app.state.agent_log, now, sent.append)
        assert stored is not None and sent == [stored.text]
        assert f"💬 Il patrimonio netto è {figure}." in stored.text
        assert stored.text.endswith(config.settings.plan_agent.disclaimer)


def test_each_rule_to_look_at_says_its_month_and_why() -> None:
    today = date(2026, 12, 8)
    contributions = RuleStatus(
        "contributions", "breach",
        figures={"expected": D("650.00"), "paid": None, "by_day": D(2)},
        notes=("transferMissing",),
    )  # fmt: skip
    rate = RuleStatus("savings_rate", "warning", figures={"rate": D("0.25"), "min": D("0.30")},
                      period="2026-11")  # fmt: skip
    from lodestar.domain.digest import due_this_month

    due = due_this_month(today, None, [], [], [], contributions=contributions)
    text = digest_text(build_digest(today, [], [contributions, rate], D(0), due))

    assert ("- Versamenti di dicembre ❌ fuori regola: Bonifico di € 650,00 non trovato: "
            "andava fatto entro il giorno 2") in text  # fmt: skip
    assert "- Tasso di risparmio ⚠️ attenzione: novembre 2026: 25% · obiettivo 30%" in text
    assert (
        "- Bonifico mensile di € 650,00: andava fatto entro il 02/12, non ancora registrato" in text
    )
    assert "Niente in scadenza" not in text


def test_a_model_that_fails_to_load_is_retried_before_the_digest_goes_without(
    engine: Engine,
) -> None:
    calls: list[str] = []
    pauses: list[float] = []

    def flaky(facts: str) -> str:
        calls.append(facts)
        if len(calls) < 3:
            raise ConnectionError("llama-server process has terminated")
        return "Spiegato."

    now = datetime(2027, 2, 1, 9, tzinfo=UTC)
    stored = digest_if_due(date(2027, 2, 1), now, DigestRepository(engine), _digest, flaky,
                           DISCLAIMER, Sent(), sleep=pauses.append)  # fmt: skip
    assert "💬 Spiegato." in stored.text and len(calls) == 3 and len(pauses) == 2

    def dead(facts: str) -> str:
        raise ConnectionError("down")

    pauses.clear()
    later = datetime(2027, 3, 1, 9, tzinfo=UTC)
    stored = digest_if_due(date(2027, 3, 1), later, DigestRepository(engine), _digest, dead,
                           DISCLAIMER, Sent(), sleep=pauses.append)  # fmt: skip
    assert "💬" not in stored.text and stored.sent_at is not None and len(pauses) == 2


def test_the_digest_waits_for_its_day_and_for_the_quiet_hours_to_end() -> None:
    from lodestar.ai.evals.plan import eval_app

    with eval_app(Scripted(messages=iter([]))) as (app, _client, _log):
        eng = app.state.engine
        notifications = app.state.config.settings.notifications.model_copy(
            update={"digest_day": 5}
        )
        settings = app.state.config.settings.model_copy(update={"notifications": notifications})
        config = app.state.config.model_copy(update={"settings": settings})
        # An answer that isn't grounded: left out, with no retry pause (only errors retry).
        chat = Scripted(messages=iter([AIMessage("Un mese tranquillo.")]))
        sent: list[str] = []

        on_the_4th = datetime(2026, 11, 4, 10, tzinfo=UTC)
        assert run_monthly_digest(config, eng, chat, app.state.agent_log, on_the_4th,
                                  sent.append) is None  # fmt: skip
        night = datetime(2026, 11, 5, 22, tzinfo=UTC)  # the 5th, 23:00 in Rome: quiet
        stored = run_monthly_digest(config, eng, chat, app.state.agent_log, night, sent.append)
        assert stored is not None and stored.sent_at is None and sent == []  # built, not sent
        morning = datetime(2026, 11, 6, 7, tzinfo=UTC)  # 08:00 in Rome
        stored = run_monthly_digest(config, eng, chat, app.state.agent_log, morning, sent.append)
        assert stored is not None and sent == [stored.text]
