"""Piano's rule status (issue #164, design §6.2, §8, ADR 0006).

The numbers come from the ledger, the positions and the buckets, as Panoramica and Portafoglio
compute them; each rule of rules.yaml is checked by `domain/rules.py`, in file order. A kind not
checked yet is listed as `not_evaluated`, never hidden.
"""

import datetime as dt
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from lodestar.adapters.config_store import CONFIG_LOCK
from lodestar.adapters.db.transactions_repo import Filters, TransactionRepository, to_line
from lodestar.adapters.rules_file import write_rules
from lodestar.api.buckets import bucket_worth
from lodestar.api.instruments import Prices, Repo, Today
from lodestar.api.overview import get_config, get_ledger, uncounted_categories
from lodestar.api.plan import P3State, load_p3_state
from lodestar.api.positions import Trades
from lodestar.config.loader import ConfigError, with_rules
from lodestar.config.models import (
    AppConfig,
    Contributions,
    DiscretionaryCap,
    EmergencyFund,
    MaturityReinvestment,
    NeverTouch,
    P1Range,
    P3Horizon,
    P4ReviewThreshold,
    QuarterlyOrder,
    Rule,
    RulesFile,
    SafetyValve,
    SavingsRate,
    Surplus,
    Trajectory,
)
from lodestar.domain import p3
from lodestar.domain import rules as check
from lodestar.domain.balances import balance_of
from lodestar.domain.buckets import Point
from lodestar.domain.errors import FieldError
from lodestar.domain.ledger import LineInput
from lodestar.domain.rules import (
    QUARTER_ENDS,
    PlanDue,
    RuleStatus,
    Sale,
    Status,
    bucket_outflows,
    lowest_balance,
    quarter_end,
)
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
    balance_on: Callable[[str, dt.date], Decimal]  # an account's balance at the end of a day
    lines: Sequence[LineInput] = ()  # the ledger since last month at least
    buys: Mapping[str, Sequence[dt.date]] = field(default_factory=dict)  # by ticker
    p3: P3State | None = None  # P3's trades, cash and maturities (#166)

    def lowest(self, account: str, month: dt.date) -> Decimal | None:
        """The account's lowest end-of-day balance in a month, up to today."""
        start = month.replace(day=1)
        end = min(months_back(start, -1) - dt.timedelta(days=1), self.today)
        opening = self.balance_on(account, start - dt.timedelta(days=1))
        known = opening != 0 or any(
            account in (line.from_account, line.to_account) and line.date < start
            for line in self.lines
        )  # an account not in the ledger yet has no balance to fall below
        return lowest_balance(account, opening, self.lines, start, end, from_opening=known)


def _valve_fired(valve: SafetyValve | None, facts: Facts) -> bool:
    """Whether the safety valve fired last month, so this month's transfer is reduced."""
    if valve is None:
        return False
    last = months_back(facts.today.replace(day=1), 1)
    lowest = facts.lowest(valve.account, last)
    return lowest is not None and lowest < valve.below


def _contributions(rule: Contributions, valve: SafetyValve | None, facts: Facts) -> RuleStatus:
    start = facts.today.replace(day=1)
    move = rule.transfer
    paid = [
        (line.date, line.amount)
        for line in facts.lines
        if start <= line.date <= facts.today
        and (line.from_account, line.to_account) == (move.from_, move.to)
    ]
    reduced = valve is not None and _valve_fired(valve, facts)
    expected = move.amount
    if reduced and valve is not None:
        expected = sum(valve.reduced_transfer.values(), Decimal(0))
    plan = rule.savings_plan
    due = None
    if plan is not None and (plan.start is None or plan.start <= facts.today):
        bought = [d for d in facts.buys.get(plan.instrument, ()) if start <= d <= facts.today]
        due = PlanDue(plan.amount, plan.by_day, bought)
    return check.contributions(facts.today, paid, expected, move.by_day, reduced, due)


def _surplus(rule: Surplus, facts: Facts) -> RuleStatus:
    last_end = facts.today.replace(day=1) - dt.timedelta(days=1)
    end = last_end if last_end.month in QUARTER_ENDS else quarter_end(facts.today)
    balance = facts.balance_on(rule.account, min(end, facts.today))
    destination = next(
        (
            d.bucket
            for d in rule.destination
            if (d.from_ is None or d.from_ <= end) and (d.until is None or end <= d.until)
        ),
        None,
    )
    return check.surplus(facts.today, balance, end, rule.above, rule.keep, destination)


def _one(rule: Rule, facts: Facts, valve: SafetyValve | None = None) -> RuleStatus:
    zero = Decimal(0)
    match rule:
        case SafetyValve():
            lowest = facts.lowest(rule.account, facts.today)
            return check.safety_valve(rule.account, lowest, rule.below, rule.reduced_transfer,
                                      _valve_fired(rule, facts))  # fmt: skip
        case Contributions():
            return _contributions(rule, valve, facts)
        case Surplus():
            return _surplus(rule, facts)
        case QuarterlyOrder() if facts.p3 is not None:
            return p3.quarterly_order(facts.today, rule.months, facts.p3.orders)
        case MaturityReinvestment() if facts.p3 is not None:
            found = p3.maturities(facts.p3.trades, facts.today, rule.within_days)
            return p3.maturity_reinvestment(found, facts.today)
        case P3Horizon() if facts.p3 is not None:
            if facts.p3.house_date is None:
                return check.unknown(rule.kind, "noHouseDate", rule.bucket)
            held = p3.held_bonds(facts.p3.trades, facts.today)
            return p3.p3_horizon(held, facts.p3.house_date, rule.months_before_house_date,
                                 rule.switch_to, facts.today)  # fmt: skip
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
    valve = next((r for r in rules if isinstance(r, SafetyValve)), None)
    return [replace(_one(r, facts, valve), plan_section=tuple(r.plan_section)) for r in rules]


class RuleStatusOut(BaseModel):
    kind: str
    status: Status
    plan_section: list[str]
    figures: dict[str, Decimal | None]  # the numbers behind the status, by name
    subject: str | None  # the account or bucket checked
    period: str | None  # YYYY-MM, when about another month than the current one
    reason: str | None  # why it was not evaluated
    dates: dict[str, dt.date]  # the days behind it: due, deadline, maturity…
    notes: list[str]  # what the numbers mean, as keys the UI translates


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
    buys: dict[str, list[dt.date]] = {}
    for t in trades.all():
        spec = instruments.get(t.instrument_id)
        if t.side == "buy" and spec is not None:
            for key in {spec.ticker, spec.name} - {None}:
                buys.setdefault(str(key), []).append(t.date)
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
        balance_on=lambda account, day: balance_of(ledger.totals(account, day)),
        lines=lines,
        buys=buys,
        p3=load_p3_state(config, ledger, trades, repo, today),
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
                notes=list(s.notes),
                dates=s.dates,
            )
            for s in evaluate(config.rules, facts)
        ],
    )


# The Regole form (#169, ADR 0030): read and write rules.yaml.

_WHERE = re.compile(r"rules\[(\d+)\](?:\.([\w\[\].]+))?")


def _field(problem: str) -> str:
    """'rules.yaml → rules[3].transfer.amount: …' → 'rules.3.transfer.amount'."""
    found = _WHERE.search(problem)
    if found is None:
        return "rules"
    rest = (found.group(2) or "").replace("[", ".").replace("]", "")
    return ".".join(p for p in ("rules", found.group(1), *rest.split(".")) if p)


@router.get("")
def read_rules(config: Annotated[AppConfig, Depends(get_config)]) -> RulesFile:
    """rules.yaml as the app holds it, in file order."""
    return RulesFile(rules=config.rules)


@router.put("")
def write_rules_file(body: dict[str, Any], request: Request) -> RulesFile:
    """Check the new rules as at startup, write rules.yaml back (comments kept, the old one in
    config/.backups/) and use them at once. Kinds, order and plan sections can't change here.
    One save at a time (#258): each starts from the config the one before it left."""
    with CONFIG_LOCK:
        return _write_rules_file(body, request)


def _write_rules_file(body: dict[str, Any], request: Request) -> RulesFile:
    config: AppConfig = request.app.state.config
    new = body.get("rules")
    if not isinstance(new, list) or len(new) != len(config.rules):
        raise FieldError("error.rulesShape", "rules", "the same rules, in the same order")
    for i, (old, item) in enumerate(zip(config.rules, new, strict=True)):
        if not isinstance(item, dict) or item.get("kind") != old.kind:
            raise FieldError("error.rulesShape", f"rules.{i}.kind", f"rules[{i}]: kind is fixed")
        if list(item.get("plan_section") or []) != list(old.plan_section):
            raise FieldError("error.rulesShape", f"rules.{i}.plan_section",
                             f"rules[{i}]: plan_section is fixed")  # fmt: skip
    try:
        updated = with_rules(config, body)
    except ConfigError as exc:
        first = str(exc).splitlines()[0]
        raise FieldError("error.invalidRule", _field(first), first) from exc
    write_rules(Path(request.app.state.config_dir) / "rules.yaml", updated.rules)
    request.app.state.config = updated
    return RulesFile(rules=updated.rules)
