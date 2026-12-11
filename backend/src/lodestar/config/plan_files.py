"""A plan proposal built into the plan's files (issue #195, ADR 0032). Deterministic, no model.

`build_plan` returns `plan.md` as text and the YAML files' contents as plain data, in the
template's shape: plan.md's numbered sections are the ones the thirteen rules cite. Every derived
number comes from domain/plan_builder.py. Accounts and categories are checked against the
current config; a problem is returned, not raised, so the preview can show it.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from lodestar.config.models import AppConfig
from lodestar.config.proposal import MONEY_MARKET_ETF, PlanProposal
from lodestar.domain.plan_builder import (
    emergency_amount,
    p1_range,
    reduced_transfer,
    surplus_until,
    trajectory,
    trajectory_warning,
)

COUNTRY_NAMES = {"IT": "Italian", "DE": "German", "FR": "French", "ES": "Spanish"}
MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August",
               "September", "October", "November", "December"]  # fmt: skip
DEFAULT_GOALS = [
    "Keep day-to-day liquidity calm and predictable.",
    "Hold an emergency fund that is never touched.",
    "Save the house down payment in safe, dated instruments.",
    "Grow long-term wealth with a single global ETF, untouched for decades.",
]
NEVER_BUY_FIXED = [
    "BTP Valore / Italia / Più",
    "inflation-linked bonds",
    "CCT",
    "bond ETFs",
    "thematic, single-country or leveraged ETFs",
    "single stocks",
    "crypto",
    "commodities",
    "insurance products",
]
P4_NAMES = {"VWCE": "VWCE (FTSE All-World)", "SWDA": "SWDA (MSCI World)"}


@dataclass(frozen=True)
class BuiltPlan:
    plan_md: str
    buckets: list[dict[str, Any]]
    rules: list[dict[str, Any]]
    policy: dict[str, Any]
    discretionary: set[str]
    disclaimer: str
    spending: Decimal  # the monthly spending the numbers use
    spending_from_ledger: bool
    problems: list[str] = field(default_factory=list)
    new_accounts: list[dict[str, Any]] = field(default_factory=list)  # for accounts.yaml


def eur(amount: Decimal) -> str:
    """€1,200 or €62.50, as plan.md writes money."""
    whole = amount == amount.to_integral_value()
    return f"€{amount:,.0f}" if whole else f"€{amount:,.2f}"


def _date(day: date) -> str:
    return day.isoformat()


def _never_buy(countries: Sequence[str]) -> list[str]:
    """The template's never-buy list, with the government bonds outside the chosen countries."""
    return [*NEVER_BUY_FIXED[:3], f"government bonds other than {_countries(countries)}",
            *NEVER_BUY_FIXED[3:]]  # fmt: skip


def _expected(item: Any) -> str:
    if item.expected:
        return str(item.expected)
    return item.expected_date.strftime("%d/%m/%Y") if item.expected_date else ""


def _sentence(text: str) -> str:
    return text[:1].upper() + text[1:]


def _countries(countries: Sequence[str]) -> str:
    places = {"IT": "Italy", "DE": "Germany", "FR": "France", "ES": "Spain"}
    return " and ".join(places[c] for c in countries)


def _problems(p: PlanProposal, config: AppConfig) -> list[str]:
    existing = {a.name for a in config.accounts}
    out = [f"new_accounts: {a.name!r} is already in accounts.yaml"
           for a in p.new_accounts if a.name in existing]  # fmt: skip
    accounts = existing | {a.name for a in p.new_accounts}
    categories = {c.name for c in config.categories}
    wanted = [("flows.liquidity_account", p.flows.liquidity_account),
              ("flows.broker_account", p.flows.broker_account)]  # fmt: skip
    if p.emergency.deposit_account is not None:
        wanted.append(("emergency.deposit_account", p.emergency.deposit_account))
    out += [f"{where}: unknown account {name!r}" for where, name in wanted if name not in accounts]
    out += [f"spending.discretionary: unknown category {name!r}"
            for name in p.spending.discretionary if name not in categories]  # fmt: skip
    return out


def build_plan(
    p: PlanProposal, config: AppConfig, today: date, ledger_spending: Decimal | None
) -> BuiltPlan:
    spending = ledger_spending if ledger_spending else p.flows.essential_spending
    p1 = p1_range(spending, p.profile.net_income)
    house = p.house
    contributions = {"P3": house.monthly_contribution, "P4": p.long_term.monthly_contribution}
    reduced = reduced_transfer(contributions)
    transfer = house.monthly_contribution + p.long_term.monthly_contribution
    until = surplus_until(house.house_date)
    points = trajectory(today, house.current_value, house.monthly_contribution, house.house_date)
    warning = trajectory_warning(house.monthly_contribution)
    fund = emergency_amount(p.emergency.months_of_spending, spending)
    countries = [b.country for b in house.pair]
    account = p.flows.liquidity_account

    buckets: list[dict[str, Any]] = [
        {"id": "P1", "name": "Liquidità", "purpose": "Day-to-day spending", "risk": "none",
         "target": {"min": p1.min, "max": p1.max}, "monthly_contribution": Decimal(0),
         "horizon": "ongoing"},
        {"id": "P2", "name": "Fondo emergenza", "purpose": "Real emergencies only",
         "risk": "very low", "target": {"months_of_spending": p.emergency.months_of_spending},
         "monthly_contribution": Decimal(0), "horizon": "ongoing"},
        {"id": "P3", "name": "Casa", "purpose": "House down payment", "risk": "low",
         "target": house.target, "monthly_contribution": house.monthly_contribution,
         "horizon": house.house_date, "expected_house_date": house.house_date},
        {"id": "P4", "name": "Lungo termine", "purpose": "Long-term growth", "risk": "high",
         "target": None, "monthly_contribution": p.long_term.monthly_contribution,
         "horizon": p.long_term.horizon},
    ]  # fmt: skip

    savings_plan = (
        {"instrument": p.long_term.instrument, "amount": p.long_term.monthly_contribution,
         "by_day": p.long_term.savings_plan_day}
        if p.long_term.monthly_contribution > 0 else None
    )  # fmt: skip
    contributions_rule: dict[str, Any] = {
        "kind": "contributions",
        "transfer": {"from": account, "to": p.flows.broker_account, "amount": transfer,
                     "by_day": p.flows.transfer_day},
        "plan_section": ["3"],
    }  # fmt: skip
    if savings_plan is not None:
        contributions_rule = {**contributions_rule, "savings_plan": savings_plan}
        contributions_rule["plan_section"] = contributions_rule.pop("plan_section")
    rules: list[dict[str, Any]] = [
        {"kind": "discretionary_cap", "limit": p.spending.cap, "period": "month",
         "net_of_refunds": True, "plan_section": ["5.6"]},
        {"kind": "p1_range", "account": account, "min": p1.min, "max": p1.max,
         "plan_section": ["5.2"]},
        {"kind": "safety_valve", "account": account, "below": p1.min,
         "reduced_transfer": reduced, "plan_section": ["5.2"]},
        {"kind": "surplus", "account": account, "above": p1.max, "keep": p1.keep,
         "when": "quarter_end",
         "destination": [{"bucket": "P3", "until": until},
                         {"bucket": "P4", "from": until + timedelta(days=1)}],
         "plan_section": ["5.2"]},
        contributions_rule,
        {"kind": "quarterly_order", "bucket": "P3", "months": list(house.order_months),
         "cash_from": {"date": house.cash_date, "amount": house.cash}, "plan_section": ["5.4"]},
        {"kind": "maturity_reinvestment", "bucket": "P3",
         "within_days": house.reinvest_within_days, "plan_section": ["5.4"]},
        {"kind": "p3_horizon", "bucket": "P3", "switch_to": MONEY_MARKET_ETF,
         "months_before_house_date": house.switch_months_before, "plan_section": ["5.4"]},
        {"kind": "trajectory", "bucket": "P3", "warning_below": warning,
         "points": [{"date": d, "value": v} for d, v in points], "plan_section": ["7"]},
        {"kind": "emergency_fund", "bucket": "P2",
         "months_of_spending": p.emergency.months_of_spending,
         "average_over_months": p.emergency.average_over_months, "plan_section": ["5.3"]},
        {"kind": "never_touch", "buckets": ["P2", "P4"], "plan_section": ["5.1"]},
        {"kind": "p4_review_threshold", "bucket": "P4", "above": p.long_term.review_above,
         "plan_section": ["5.5"]},
        {"kind": "savings_rate", "min": p.spending.savings_rate, "plan_section": ["3"]},
    ]  # fmt: skip

    p2_allowed: list[Any] = []
    for holding in p.emergency.holdings:
        if holding == "money_market_etf":
            p2_allowed.append(MONEY_MARKET_ETF)
        elif holding == "deposit_account":
            p2_allowed.append({"kind": "deposit_account", "account": p.emergency.deposit_account})
        else:
            p2_allowed.append({"kind": "govt_bond",
                               "countries": list(p.emergency.short_bond_countries),
                               "max_months_to_maturity": 12})  # fmt: skip
    p4: dict[str, Any] = {"allowed": [p.long_term.instrument]}
    if p.long_term.review_add:
        p4["under_review"] = [p.long_term.review_add]
    extra = [c for c in p.emergency.short_bond_countries if c not in countries]
    never_buy = _never_buy([*countries, *extra])
    policy: dict[str, Any] = {
        "buckets": {
            "P2": {"allowed": p2_allowed},
            "P3": {
                "allowed": [{"kind": "govt_bond", "countries": countries, "coupon": "fixed",
                             "repayment": "single", "max_price": 100,
                             "mature_by": "expected_house_date"}],
                "alternation_pair": [
                    {k: v for k, v in {"country": b.country, "name": b.name, "isin": b.isin,
                                       "maturity": b.maturity, "lot": b.lot}.items()
                     if v is not None}
                    for b in house.pair
                ],
                "fallback": MONEY_MARKET_ETF,
            },
            "P4": p4,
        },
        "never_buy": never_buy,
    }  # fmt: skip

    plan_md = _plan_md(p, today, spending, ledger_spending is not None and ledger_spending > 0,
                       p1, reduced, transfer, until, points, warning, fund,
                       never_buy)  # fmt: skip
    new_accounts = [a.model_dump(exclude_defaults=True) | {"type": a.type, "bucket": a.bucket}
                    for a in p.new_accounts]  # fmt: skip
    return BuiltPlan(
        plan_md, buckets, rules, policy, set(p.spending.discretionary), p.disclaimer,
        spending, bool(ledger_spending), _problems(p, config), new_accounts,
    )  # fmt: skip


def _plan_md(
    p: PlanProposal,
    today: date,
    spending: Decimal,
    from_ledger: bool,
    p1: Any,
    reduced: dict[str, Decimal],
    transfer: Decimal,
    until: date,
    points: list[tuple[date, Decimal]],
    warning: Decimal,
    fund: Decimal,
    never_buy: list[str],
) -> str:
    pr, fl, em, house, lt = p.profile, p.flows, p.emergency, p.house, p.long_term
    who = ", ".join(str(x) for x in (pr.name, pr.age, pr.job, pr.city) if x)
    salary = f"net salary {eur(pr.net_income)} a month ({pr.payments_per_year} payments)"
    profile = f"{who}, {salary}." + (f" {pr.notes}" if pr.notes else "")
    goals = p.goals or DEFAULT_GOALS
    pair = [b for b in house.pair]
    countries = " and ".join(COUNTRY_NAMES[b.country] for b in pair)
    months = ", ".join(MONTH_NAMES[m - 1] for m in house.order_months)
    house_when = f"{MONTH_NAMES[house.house_date.month - 1]} {house.house_date.year}"
    lots = [f"{b.name} in whole lots of {eur(b.lot)} nominal" for b in pair if b.lot]
    p2_parts = []
    for holding in em.holdings:
        if holding == "money_market_etf":
            p2_parts.append(f"{MONEY_MARKET_ETF} (money-market ETF) on {fl.broker_account}")
        elif holding == "deposit_account":
            p2_parts.append(f"the deposit account {em.deposit_account}")
        else:
            p2_parts.append(f"{_countries(em.short_bond_countries)} government bonds maturing "
                            "within 12 months")  # fmt: skip
    spending_source = (
        f"{em.average_over_months}-month average from the ledger" if from_ledger
        else "estimated, until the ledger has a full month"
    )  # fmt: skip
    review = (
        f"review whether to add {lt.review_add}. Never automatic." if lt.review_add
        else "review the long-term allocation. Never automatic."
    )  # fmt: skip
    lines = [
        f"# Financial plan: {pr.name}",
        "",
        f"> Built by Lodestar from a plan proposal on {today.strftime('%d/%m/%Y')}. Rules in "
        "`rules.yaml` point to the numbered sections below.",
        "",
        "## 1 Profile",
        "",
        profile,
        "",
        "## 2 Goals",
        "",
        *[f"{i}. {g}" for i, g in enumerate(goals, start=1)],
        "",
        "## 3 Monthly flows",
        "",
        "| Flow | Amount | When |",
        "| --- | --- | --- |",
        f"| Salary in to {fl.liquidity_account} | {eur(pr.net_income)} |"
        + (f" day {pr.salary_day} |" if pr.salary_day else " |"),
        f"| Transfer {fl.liquidity_account} → {fl.broker_account} | {eur(transfer)} |"
        f" by day {fl.transfer_day} |",
        f"| of which P3 (bond cash) | {eur(house.monthly_contribution)} | |",
        f"| of which P4 ({lt.instrument} savings plan) | {eur(lt.monthly_contribution)} |"
        f" executed by day {lt.savings_plan_day} |",
        f"| Living costs | ~{eur(fl.essential_spending)} | through the month |",
        "",
        f"Each month at least {(p.spending.savings_rate * 100).normalize():f}% of income is saved.",
        "",
        "## 4 Pillars",
        "",
        "### 4.1 P1 Liquidity",
        "",
        f"{fl.liquidity_account}. Pays every expense.",
        "",
        "### 4.2 P2 Emergency fund",
        "",
        f"{_sentence('; '.join(p2_parts))}. Only for real emergencies.",
        "",
        "### 4.3 P3 House",
        "",
        f"{countries} government bonds on {fl.broker_account}, all maturing on or before the "
        f"expected house date ({house_when}). Target: {eur(house.target)}.",
        "",
        "### 4.4 P4 Long term",
        "",
        f"{P4_NAMES[lt.instrument]} on {fl.broker_account} via the monthly savings plan. "
        f"Horizon: {lt.horizon}.",
        "",
        "## 5 Rules",
        "",
        "### 5.1 Never touch",
        "",
        "Money never leaves P2 or P4, except a real emergency (P2) or retirement (P4).",
        "",
        "### 5.2 Liquidity range",
        "",
        f"{fl.liquidity_account} stays between {eur(p1.min)} and {eur(p1.max)}.",
        "",
        f"- **Safety valve:** if it drops below {eur(p1.min)}, next month's transfer is halved ("
        + ", ".join(f"{eur(v)} to {k}" for k, v in reduced.items())
        + ").",
        f"- **Surplus:** at the end of each quarter, anything above {eur(p1.max)} is cut back to "
        f"{eur(p1.keep)}; the excess goes to P3 until the end of {until.year}, then to P4.",
        "",
        "### 5.3 Emergency fund",
        "",
        f"P2 holds at least {em.months_of_spending} months of average spending "
        f"({em.average_over_months}-month average): about {eur(fund)} today, at "
        f"{eur(spending)} a month ({spending_source}).",
        "",
        "### 5.4 House bonds",
        "",
        "1. Every P3 bond matures on or before the expected house date.",
        f"2. Less than {house.switch_months_before} months before that date, new P3 money goes "
        f"to {MONEY_MARKET_ETF} instead.",
        f"3. One order a quarter (end of {months}) with all P3 cash on {fl.broker_account}, "
        f"alternating the pair ({', '.join(b.name for b in pair)})"
        + (f"; {'; '.join(lots)}, the remainder waits for the next order" if lots else "")
        + ".",
        f"4. A bond that matures is reinvested within {house.reinvest_within_days} days in the "
        "same country's pair.",
        "",
        "### 5.5 Long term",
        "",
        f"When P4 passes {eur(lt.review_above)}, {review}",
        "",
        "### 5.6 Spending",
        "",
        f"Discretionary spending ({', '.join(p.spending.discretionary)}) stays at or below "
        f"{eur(p.spending.cap)} a month, net of refunds in the same category.",
        "",
        "### 5.7 Planned expenses",
        "",
        *(
            [
                "| Item | Amount | Expected |",
                "| --- | --- | --- |",
                *[f"| {i.name} | {eur(i.amount)} | {_expected(i)} |" for i in p.planned],
            ]
            if p.planned
            else ["None for now."]
        ),
        "",
        "### 5.8 Never buy",
        "",
        ", ".join(never_buy) + ".",
        "",
        "## 6 Calendar",
        "",
        "| When | What |",
        "| --- | --- |",
        f"| Day 1 | Check the five numbers: {fl.liquidity_account} between {eur(p1.min)} and "
        f"{eur(p1.max)}; the {eur(transfer)} transfer and the {eur(lt.monthly_contribution)} "
        f"{lt.instrument} plan done last month; net worth; P3 against the trajectory; last "
        f"month's discretionary spending within {eur(p.spending.cap)} |",
        f"| Day {fl.transfer_day} | Transfer {eur(transfer)} to {fl.broker_account} |",
        f"| Day {lt.savings_plan_day} | {lt.instrument} savings plan executes |",
        f"| End of {months} | Quarterly P3 order; check the liquidity surplus |",
        "| January | Review the expected house date |",
        "",
        "## 7 Trajectory",
        "",
        "| Date | P3 projected value |",
        "| --- | --- |",
        *[f"| {_date(d)} | {eur(v)} |" for d, v in points],
        "",
        f"Warning when P3 is more than {eur(warning)} below the projection for that date.",
        "",
        "## Disclaimer",
        "",
        p.disclaimer,
        "",
    ]
    return "\n".join(lines)
