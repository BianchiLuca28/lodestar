"""Event alerts on Telegram (design §8, #173).

At startup and hourly, while Telegram is on, the events of today (`domain/alerts.py`) are written
in Italian by code, without any model, and each one not sent yet is sent and its key stored. A
failed send is not stored, so it is retried the next hour. Each kind can be switched off in
`settings.yaml → alerts`.
"""

import datetime as dt
import logging
from collections.abc import Callable, Sequence
from datetime import timedelta

from sqlalchemy import Engine

from lodestar.adapters.db.alerts_repo import SentAlertRepository
from lodestar.adapters.db.instruments_repo import InstrumentRepository
from lodestar.adapters.db.planned_expenses_repo import PlannedExpenseRepository
from lodestar.adapters.db.trades_repo import TradeRepository
from lodestar.adapters.db.transactions_repo import Filters, TransactionRepository, to_line
from lodestar.config.models import AppConfig
from lodestar.domain.alerts import (
    COUPON_WINDOW_DAYS,
    Alert,
    CouponReceived,
    MaturitySoon,
    PlannedSoon,
    alerts,
)
from lodestar.domain.notifications import in_quiet_hours
from lodestar.jobs.digest import _title, order_due, rule_statuses
from lodestar.jobs.rule_text import NOTES, note_values, rule_details
from lodestar.jobs.telegram_drafts import euro

log = logging.getLogger(__name__)

BELL = "🔔"


def _day(day: dt.date) -> str:
    return day.strftime("%d/%m/%Y")


def alert_text(alert: Alert, today: dt.date) -> str:
    """The message for one alert, in Italian, every figure from code."""
    rule = alert.rule
    match alert.kind:
        case "safety_valve" | "rule_breach" if rule is not None:
            title = "Valvola di sicurezza" if alert.kind == "safety_valve" else _title(rule)
            details = "; ".join(rule_details(rule))
            status = "scattata" if alert.kind == "safety_valve" else "❌ fuori regola"
            return f"{BELL} {title} {status}" + (f": {details}" if details else "")
        case "contributions" if rule is not None:
            note = NOTES[f"{alert.what}Missing"].format_map(note_values(rule))
            return f"{BELL} {note}"
        case "p3_order":
            due = rule.dates.get("due") if rule is not None else None
            when = f" entro il {_day(due)}" if due else ""
            order = alert.order
            if order is None or order.bond is None:
                return (
                    f"{BELL} Ordine trimestrale P3 da fare{when}: vedi Prossimo ordine P3 su Piano"
                )
            isin = f" ({order.isin})" if order.isin else ""
            return (f"{BELL} Ordine trimestrale P3 da fare{when}: {order.bond}{isin}, nominale "
                    f"{euro(order.nominal)}, costo stimato {euro(order.cost)}. Ordine limite, "
                    f"cerca per ISIN.")  # fmt: skip
        case "coupon" if alert.coupon is not None:
            c = alert.coupon
            note = f" ({c.note})" if c.note else ""
            return (f"{BELL} Cedola ricevuta il {_day(c.date)}: {euro(c.amount)}{note}. "
                    f"Va nel prossimo ordine P3.")  # fmt: skip
        case "maturity" if alert.maturity is not None:
            m = alert.maturity
            days = (m.date - today).days
            return (f"{BELL} {m.name} scade il {_day(m.date)} (tra {days} giorni): da reinvestire "
                    f"nello stesso paese, vedi Prossimo ordine P3 su Piano.")  # fmt: skip
        case "p4_review" if rule is not None:
            above = rule.figures.get("above")
            threshold = f" di {euro(above)}" if above is not None else ""
            return (f"{BELL} P4 ha superato la soglia di revisione{threshold}: è il momento di "
                    f"decidere (vedi il piano). Nulla cambia da solo.")  # fmt: skip
        case "planned_expense" if alert.planned is not None:
            p = alert.planned
            if p.expected < today:
                return (f"{BELL} Spesa prevista «{p.name}» di {euro(p.amount)}: era prevista il "
                        f"{_day(p.expected)} ed è ancora da fare.")  # fmt: skip
            return f"{BELL} Spesa prevista «{p.name}» di {euro(p.amount)} il {_day(p.expected)}."
    return f"{BELL} {alert.kind}"


def send_new(
    found: Sequence[Alert],
    today: dt.date,
    now: dt.datetime,
    sent: SentAlertRepository,
    send: Callable[[str], None],
) -> list[str]:
    """Send each alert whose key was never sent; returns the texts sent."""
    done = sent.sent_keys()
    out = []
    for alert in found:
        if alert.key in done:
            continue
        text = alert_text(alert, today)
        # Recorded before sending: an app stopped right after Telegram took it never sends it
        # again. A failed send removes the record, so it goes out next hour (#253).
        sent.add(alert.key, alert.kind, text, now)
        try:
            send(text)
        except Exception:
            sent.remove(alert.key)
            log.warning("alert %s not sent; retried next hour", alert.key, exc_info=True)
            continue
        done.add(alert.key)
        out.append(text)
    return out


def alerts_from_db(config: AppConfig, engine: Engine, today: dt.date) -> list[Alert]:
    """Today's events from the same code as the Piano and Portafoglio pages."""
    from lodestar.api.bonds import calendar
    from lodestar.api.planned_expenses import list_planned

    coupons = []
    category = config.settings.portfolio.trade_coupons
    if category is not None:
        since = Filters(date_from=today - timedelta(days=COUPON_WINDOW_DAYS), date_to=today,
                        category=category.category)  # fmt: skip
        for row in TransactionRepository(engine).all_matching(since):
            line = to_line(row)
            if row.id is None or line.from_account or not line.to_account:
                continue
            if category.subcategory is not None and line.subcategory != category.subcategory:
                continue
            coupons.append(CouponReceived(row.id, line.date, line.amount, line.note))
    bonds = calendar(InstrumentRepository(engine), TradeRepository(engine), today)
    planned = [
        PlannedSoon(p.id, p.name, p.amount, p.expected_date)
        for p in list_planned(PlannedExpenseRepository(engine), today)
        if p.status == "planned" and p.expected_date is not None
    ]
    switches = config.settings.alerts.model_dump()
    return alerts(
        today,
        rule_statuses(config, engine, today),
        order_due(config, engine, today),
        coupons,
        [MaturitySoon(m.instrument_id, m.name, m.date) for m in bonds.maturities],
        planned,
        enabled=switches,
    )


def run_alerts(
    config: AppConfig, engine: Engine, now: dt.datetime, send: Callable[[str], None]
) -> list[str]:
    """The scheduler's job: today in the app's timezone."""
    from zoneinfo import ZoneInfo

    local = now.astimezone(ZoneInfo(config.settings.timezone))
    if in_quiet_hours(local.time(), config.settings.notifications.quiet_hours):
        return []  # nothing recorded: the first hourly run after the quiet hours sends (#261)
    today = local.date()
    try:
        found = alerts_from_db(config, engine, today)
    except Exception:
        log.exception("event alerts could not be computed")
        return []
    return send_new(found, today, now, SentAlertRepository(engine), send)
