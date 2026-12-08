"""Piano's rule status (issue #164, design §6.2, §8, ADR 0006).

The numbers come from the ledger, the positions and the buckets, as Panoramica and Portafoglio
compute them; each rule of rules.yaml is checked by `domain/rules.py`, in file order. A kind not
checked yet is listed as `not_evaluated`, never hidden.
"""

import datetime as dt
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from lodestar.adapters.db.transactions_repo import Filters, TransactionRepository, to_line
from lodestar.api.buckets import bucket_worth
from lodestar.api.instruments import Prices, Repo, Today
from lodestar.api.overview import get_config, get_ledger, uncounted_categories
from lodestar.api.positions import Trades
from lodestar.config.models import (
    AppConfig,
    DiscretionaryCap,
    EmergencyFund,
    NeverTouch,
    P1Range,
    P4ReviewThreshold,
    Rule,
    SavingsRate,
    Trajectory,
)
from lodestar.domain import rules as check
from lodestar.domain.buckets import Point
from lodestar.domain.rules import RuleStatus, Sale, Status, bucket_outflows
from lodestar.domain.stats import month_summary, months_back
from lodestar.domain.trades import trade_value

router = APIRouter(prefix="/api/rules", tags=["rules"])


@dataclass(frozen=True)
class Facts:
    """Everything the rules look at, today."""

    today: dt.date
    discretionary: Decimal  # this month, net of refunds
    balances: Mapping[str, Decimal]  # per account
    last_month: dt.date  # its first day
    last_month_savings_rate: Decimal | None
    bucket_values: Mapping[str, Decimal]
    monthly_spending: Decimal | None  # average, for the emergency fund
    outflows: Mapping[str, Decimal]  # money out of each bucket this month


def _one(rule: Rule, facts: Facts) -> RuleStatus:
    zero = Decimal(0)
    match rule:
        case DiscretionaryCap():
            return check.discretionary_cap(facts.discretionary, rule.limit)
        case P1Range():
            balance = facts.balances.get(rule.account, zero)
            return check.p1_range(rule.account, balance, rule.min, rule.max)
        case SavingsRate():
            return check.savings_rate(facts.last_month_savings_rate, rule.min, facts.last_month)
        case EmergencyFund():
            value = facts.bucket_values.get(rule.bucket, zero)
            return check.emergency_fund(rule.bucket, value, facts.monthly_spending,
                                        rule.months_of_spending)  # fmt: skip
        case NeverTouch():
            return check.never_touch(rule.buckets, facts.outflows)
        case P4ReviewThreshold():
            value = facts.bucket_values.get(rule.bucket, zero)
            return check.p4_review_threshold(rule.bucket, value, rule.above)
        case Trajectory():
            points = tuple(Point(p.date, p.value) for p in rule.points)
            value = facts.bucket_values.get(rule.bucket, zero)
            return check.trajectory(rule.bucket, value, points, rule.warning_below, facts.today)
    return check.unknown(rule.kind, "notCheckedYet")


def evaluate(rules: Sequence[Rule], facts: Facts) -> list[RuleStatus]:
    """Each rule's status, in the order given, with its plan section."""
    return [replace(_one(r, facts), plan_section=tuple(r.plan_section)) for r in rules]


class RuleStatusOut(BaseModel):
    kind: str
    status: Status
    plan_section: list[str]
    figures: dict[str, Decimal | None]  # the numbers behind the status, by name
    subject: str | None  # the account or bucket checked
    period: str | None  # YYYY-MM, when about another month than the current one
    reason: str | None  # why it was not evaluated


class RulesStatusOut(BaseModel):
    date: dt.date
    rules: list[RuleStatusOut]  # in rules.yaml order


@router.get("/status")
def rules_status(
    config: Annotated[AppConfig, Depends(get_config)],
    ledger: Annotated[TransactionRepository, Depends(get_ledger)],
    trades: Trades,
    repo: Repo,
    prices: Prices,
    today: Today,
) -> RulesStatusOut:
    """Every rule of rules.yaml checked today."""
    this_month = today.replace(day=1)
    last_month = months_back(this_month, 1)
    since = months_back(this_month, 12)
    lines = [to_line(r) for r in ledger.all_matching(Filters(date_from=since, date_to=today))]
    discretionary = {c.name for c in config.categories if c.discretionary}
    uncounted = uncounted_categories(config)
    now = month_summary(lines, this_month, discretionary, None, uncounted)
    before = month_summary(lines, last_month, discretionary, None, uncounted)

    worth = bucket_worth(config, ledger, trades, repo, prices, today)
    instruments = {i.id: i.spec for i in repo.all()}
    sales = [
        Sale(t.date, spec.bucket, trade_value(t.quantity, t.price, spec.asset_class))
        for t in trades.all()
        if t.side == "sell" and (spec := instruments.get(t.instrument_id)) is not None
    ]
    accounts = {a.name: a.bucket for a in config.accounts}
    facts = Facts(
        today=today,
        discretionary=now.discretionary,
        balances={a.name: worth.balances.get(a.name, Decimal(0)) for a in config.accounts},
        last_month=last_month,
        last_month_savings_rate=before.savings_rate,
        bucket_values={b.id: worth.value(b.id) for b in config.buckets},
        monthly_spending=worth.monthly_spending,
        outflows=bucket_outflows(lines, sales, accounts, today),
    )
    return RulesStatusOut(
        date=today,
        rules=[
            RuleStatusOut(
                kind=s.kind,
                status=s.status,
                plan_section=list(s.plan_section),
                figures=s.figures,
                subject=s.subject,
                period=s.period,
                reason=s.reason,
            )
            for s in evaluate(config.rules, facts)
        ],
    )
