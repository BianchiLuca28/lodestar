"""The monthly digest on Telegram (design §8, §4 flow 2, #172).

Once per month, at startup and then hourly, the digest of the current month is built if it is
not stored yet: the five numbers, the rules not ok and what is due, all from code
(`domain/digest.py`), then a short explanation by the plan agent, checked as every answer is.
With the model down it goes out without the explanation. It is stored before it is sent, and
marked sent after, so a restart never sends it twice; a failed send is retried the next hour.
Piano shows the latest one.
"""

import datetime as dt
import logging
import time
from collections.abc import Callable
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import Engine

from lodestar.adapters.db.digests_repo import DigestRepository, StoredDigest
from lodestar.adapters.db.instruments_repo import InstrumentRepository
from lodestar.adapters.db.planned_expenses_repo import PlannedExpenseRepository
from lodestar.adapters.db.prices_repo import PriceRepository
from lodestar.adapters.db.trades_repo import TradeRepository
from lodestar.adapters.db.transactions_repo import TransactionRepository
from lodestar.config.models import AppConfig
from lodestar.domain.dates import MONTHS
from lodestar.domain.digest import (
    CouponDue,
    Digest,
    Due,
    MaturityDue,
    OrderDue,
    PlannedDue,
    build_digest,
    due_this_month,
    last_day_of_previous_month,
)
from lodestar.domain.notifications import digest_due, in_quiet_hours
from lodestar.domain.rules import RuleStatus
from lodestar.jobs.rule_text import rule_details
from lodestar.jobs.telegram_drafts import euro

if TYPE_CHECKING:
    from langchain_core.language_models import BaseChatModel

    from lodestar.adapters.agent_log import AgentLog

log = logging.getLogger(__name__)

# The question the plan agent answers about the digest; the digest itself goes with it as data.
QUESTION = (
    "This is this month's digest of my plan, computed by the app (in the tool result below). "
    "Explain it to me in at most three short sentences: what stands out and what to do first "
    "this month. Do not repeat the whole list. A deadline the digest marks as not done "
    '("andava fatto entro il 03/11, non ancora registrato") has passed: say it was due then '
    'and is overdue ("era dovuto il 03/11"), never "entro il 03/11". Say only what the '
    'digest says: no judgements, warnings or encouragement of your own (no "è urgente", '
    '"disciplina", "è fondamentale").'
)  # #264: the tense of past deadlines, no filler

RULE_TITLES = {
    "discretionary_cap": "Tetto spese discrezionali",
    "p1_range": "Liquidità su {subject}",
    "savings_rate": "Tasso di risparmio",
    "emergency_fund": "Fondo emergenza",
    "never_touch": "Mai toccare P2 e P4",
    "p4_review_threshold": "Revisione P4",
    "trajectory": "Traiettoria {subject}",
    "safety_valve": "Valvola di sicurezza",
    "surplus": "Eccedenza di fine trimestre",
    "contributions": "Versamenti del mese",
    "quarterly_order": "Ordine trimestrale",
    "maturity_reinvestment": "Reinvestimento scadenze",
    "p3_horizon": "Orizzonte P3",
}
STATUS = {
    "ok": "✅ in regola",
    "warning": "⚠️ attenzione",
    "breach": "❌ fuori regola",
    "not_evaluated": "❔ non verificata",
}
MISSING = "non disponibile"


def month_name(day: dt.date) -> str:
    return f"{MONTHS[day.month - 1]} {day.year}"


def _day(day: dt.date) -> str:
    return day.strftime("%d/%m")


def _title(rule: RuleStatus) -> str:
    return RULE_TITLES.get(rule.kind, rule.kind).format(subject=rule.subject or "")


def _figure(rule: RuleStatus | None, name: str) -> Decimal | None:
    return rule.figures.get(name) if rule is not None else None


def _done(value: bool | None) -> str:
    return MISSING if value is None else "✅ fatto" if value else "❌ non fatto"


def _five(d: Digest) -> list[str]:
    closed = MONTHS[d.closed.month - 1]
    lines = []
    balance, low, high = (_figure(d.liquidity, n) for n in ("balance", "min", "max"))
    if d.liquidity is not None and balance is not None and low is not None and high is not None:
        lines.append(f"1. Liquidità su {d.liquidity.subject}: {euro(balance)} "
                     f"(da tenere tra {euro(low)} e {euro(high)}) "
                     f"{STATUS[d.liquidity.status]}")  # fmt: skip
    else:
        lines.append(f"1. Liquidità: {MISSING}")
    versamenti = f"2. Versamenti di {closed}: bonifico {_done(d.transfer_done)}"
    if d.plan_done is not None:
        versamenti += f" · piano di accumulo {_done(d.plan_done)}"
    lines.append(versamenti)
    lines.append(f"3. Patrimonio netto: {euro(d.net_worth)}")
    value, projected, gap = (_figure(d.trajectory, n) for n in ("value", "projected", "gap"))
    if d.trajectory is not None and value is not None and projected is not None and gap is not None:
        lines.append(f"4. {d.trajectory.subject}: {euro(value)} contro {euro(projected)} "
                     f"previsti dalla traiettoria ({euro(abs(gap))} "
                     f"{'sopra' if gap >= 0 else 'sotto'}) "
                     f"{STATUS[d.trajectory.status]}")  # fmt: skip
    else:
        lines.append(f"4. Traiettoria: {MISSING}")
    spent, limit = _figure(d.discretionary, "spent"), _figure(d.discretionary, "limit")
    if d.discretionary is not None and spent is not None and limit is not None:
        lines.append(f"5. Spese discrezionali di {closed}: {euro(spent)} su {euro(limit)} "
                     f"{STATUS[d.discretionary.status]}")  # fmt: skip
    else:
        lines.append(f"5. Spese discrezionali di {closed}: {MISSING}")
    return lines


def _attention(rule: RuleStatus, month: dt.date) -> str:
    """A rule to look at: its title (with the month it is about), status and why, from code."""
    title = (
        f"Versamenti di {MONTHS[month.month - 1]}" if rule.kind == "contributions" else _title(rule)
    )
    details = "; ".join(rule_details(rule))
    return f"- {title} {STATUS[rule.status]}" + (f": {details}" if details else "")


def _due(item: Due) -> str:
    when = f"{_day(item.date)} " if item.date else ""
    match item.kind:
        case "january_review":
            return "- Gennaio: rivedi la data prevista per la casa (buckets.yaml)"
        case "planned":
            amount = euro(item.amount) if item.amount is not None else ""
            return f"- {when}Spesa prevista «{item.name}»: {amount}"
        case "coupon":
            amount = euro(item.amount) if item.amount is not None else ""
            return f"- {when}Cedola {item.name}: {amount} netti"
        case "maturity":
            return f"- {when}Scadenza {item.name}: reinvesti nello stesso paese"
        case "transfer" | "savings_plan":
            what, done = (
                ("Bonifico mensile", "fatto") if item.kind == "transfer" else ("PAC", "eseguito")
            )
            amount = euro(item.amount) if item.amount is not None else ""
            if item.overdue:
                late = f"andava {done} entro il {when.strip()}, non ancora registrato"
                return f"- {what} di {amount}: {late}"
            return f"- {what} di {amount}: entro il {when.strip()}"
        case "p3_order":
            bond = f"{item.name} ({item.isin})" if item.name else "vedi Piano"
            nominal = euro(item.nominal) if item.nominal is not None else MISSING
            cost = euro(item.amount) if item.amount is not None else MISSING
            return (f"- Entro il {when.strip()}: ordine trimestrale P3, {bond}, nominale "
                    f"{nominal}, costo stimato {cost} (ordine limite, cerca per ISIN)")  # fmt: skip


def digest_text(d: Digest) -> str:
    """The digest in Italian, as sent on Telegram (without explanation and disclaimer)."""
    parts = [f"📊 Riepilogo di {month_name(d.month)}", "", "I cinque numeri", *_five(d)]
    if d.attention:
        parts += ["", "Regole da guardare"]
        parts += [_attention(r, d.month) for r in d.attention]
    else:
        parts += ["", "Tutte le regole sono in regola ✅"]
    parts += ["", f"Da fare a {MONTHS[d.month.month - 1]}"]
    parts += [_due(i) for i in d.due] if d.due else ["- Niente in scadenza"]
    return "\n".join(parts)


def full_text(facts: str, explanation: str | None, disclaimer: str) -> str:
    parts = [facts]
    if explanation:
        parts.append(f"💬 {explanation}")
    if disclaimer:
        parts.append(disclaimer)
    return "\n\n".join(parts)


def rule_statuses(config: AppConfig, engine: Engine, day: dt.date) -> list[RuleStatus]:
    """Every rule's status on `day`, as Piano computes it."""
    from lodestar.api.rules import rules_status

    out = rules_status(config, TransactionRepository(engine), TradeRepository(engine),
                       InstrumentRepository(engine), PriceRepository(engine), day)  # fmt: skip
    return [
        RuleStatus(
            r.kind,
            r.status,
            tuple(r.plan_section),
            dict(r.figures),
            r.subject,
            r.period,
            r.reason,
            tuple(r.notes),
            dict(r.dates),
        )  # fmt: skip
        for r in out.rules
    ]


def order_due(config: AppConfig, engine: Engine, today: dt.date) -> OrderDue | None:
    """The next quarterly P3 order, as Piano's "Prossimo ordine P3" card computes it."""
    from lodestar.api.plan import next_p3_order

    out = next_p3_order(config, TransactionRepository(engine), TradeRepository(engine),
                        InstrumentRepository(engine), PriceRepository(engine), today)  # fmt: skip
    if out.due is None:
        return None
    bond = out.bond
    return OrderDue(out.due, bond.name if bond else out.switch_to, bond.isin if bond else None,
                    out.nominal, out.cost)  # fmt: skip


def build_from_db(config: AppConfig, engine: Engine, today: dt.date) -> Digest:
    """The digest from the same code as the Piano and Portafoglio pages."""
    from lodestar.api.bonds import calendar
    from lodestar.api.overview import net_worth
    from lodestar.api.planned_expenses import list_planned

    ledger, trades = TransactionRepository(engine), TradeRepository(engine)
    repo, prices = InstrumentRepository(engine), PriceRepository(engine)
    worth = net_worth(config, ledger, repo, trades, prices, f"{today:%Y-%m}")
    total = (
        worth[-1].cash + sum((b.value for b in worth[-1].positions), Decimal(0))
        if worth
        else Decimal(0)
    )
    order = order_due(config, engine, today)
    now = rule_statuses(config, engine, today)
    bonds = calendar(repo, trades, today)
    planned = [
        PlannedDue(p.name, p.amount, p.expected_date)
        for p in list_planned(PlannedExpenseRepository(engine), today)
        if p.status == "planned"
    ]
    due = due_this_month(
        today,
        order,
        [CouponDue(c.date, c.name, c.net) for c in bonds.coupons],
        [MaturityDue(m.date, m.name) for m in bonds.maturities],
        planned,
        contributions=next((r for r in now if r.kind == "contributions"), None),
    )
    closed_day = last_day_of_previous_month(today)
    return build_digest(today, rule_statuses(config, engine, closed_day), now, total, due)


DIGEST_DELAY_MIN = 3  # after startup
EXPLAIN_ATTEMPTS = 3
EXPLAIN_PAUSE_S = 60.0


def _explained(
    facts: str, explain: Callable[[str], str | None], attempts: int, sleep: Callable[[float], None]
) -> str | None:
    for attempt in range(1, attempts + 1):
        try:
            return explain(facts)
        except Exception:  # the model is down or failed to load
            if attempt == attempts:
                log.warning("the digest goes out without an explanation", exc_info=True)
                return None
            log.info("the digest's explanation failed (attempt %d); retrying", attempt)
            sleep(EXPLAIN_PAUSE_S)
    return None


def digest_if_due(
    today: dt.date,
    now: dt.datetime,
    digests: DigestRepository,
    build: Callable[[dt.date], Digest],
    explain: Callable[[str], str | None],
    disclaimer: str,
    send: Callable[[str], None] | None,
    attempts: int = EXPLAIN_ATTEMPTS,
    sleep: Callable[[float], None] = time.sleep,
) -> StoredDigest | None:
    """Build this month's digest once, then send it once. Returns it (None if building failed).

    A model that fails (Ollama's runner can crash while loading onto the GPU) is asked again
    after a pause, `attempts` times in all; then the digest goes out without the explanation.
    """
    month = f"{today:%Y-%m}"
    stored = digests.get(month)
    if stored is None:
        try:
            facts = digest_text(build(today))
        except Exception:
            log.exception("the monthly digest could not be built")
            return None
        explanation = _explained(facts, explain, attempts, sleep)
        stored = digests.add(month, full_text(facts, explanation, disclaimer), now)
    if send is not None and stored.sent_at is None:
        # Recorded before sending: an app stopped right after Telegram took it never sends it
        # again. A failed send clears the mark, so it goes out next hour (#253).
        digests.mark_sent(month, now)
        try:
            send(stored.text)
        except Exception:
            digests.mark_sent(month, None)
            log.warning("the monthly digest was not sent; retried next hour", exc_info=True)
            return stored
        stored = digests.get(month) or stored
    return stored


def run_monthly_digest(
    config: AppConfig,
    engine: Engine,
    chat: "BaseChatModel",
    agent_log: "AgentLog",
    now: dt.datetime,
    send: Callable[[str], None] | None,
) -> StoredDigest | None:
    """The scheduler's job: today in the app's timezone, the plan agent as explainer."""
    import uuid
    from zoneinfo import ZoneInfo

    from lodestar.ai.graphs.plan_agent import AgentLimits, PlanAgent
    from lodestar.api.ask import ApiSources, ordered_sections

    local = now.astimezone(ZoneInfo(config.settings.timezone))
    today = local.date()
    notifications = config.settings.notifications
    digests = DigestRepository(engine)
    if not digest_due(today.day, notifications.digest_day):  # its day not reached yet (#261)
        return digests.get(f"{today:%Y-%m}")
    if in_quiet_hours(local.time(), notifications.quiet_hours):
        send = None  # built now, sent at the first hourly run after the quiet hours (#261)
    settings = config.settings.plan_agent
    limits = AgentLimits(
        settings.max_tool_calls, settings.tool_timeout_s, settings.answer_timeout_s
    )
    # No disclaimer from the agent: the digest ends with it, explanation or not.
    agent = PlanAgent(chat, limits, "", agent_log.for_question("digest-" + uuid.uuid4().hex[:6]))

    def explain(facts: str) -> str | None:
        sources = ApiSources(config, TransactionRepository(engine), TradeRepository(engine),
                             InstrumentRepository(engine), PriceRepository(engine),
                             PlannedExpenseRepository(engine), today)  # fmt: skip
        answer = agent.ask(QUESTION, sources, today, ordered_sections(config.plan), facts=facts)
        return answer.text if answer.verified else None

    return digest_if_due(
        today,
        now,
        digests,
        lambda day: build_from_db(config, engine, day),
        explain,
        settings.disclaimer,
        send,
    )
