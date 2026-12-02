"""Panoramica: how a month or year went, and what each trip cost (design §8, F10).

The numbers come from domain/stats.py.
"""

import datetime as dt
import re
from decimal import Decimal
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from lodestar.adapters.db.transactions_repo import Filters, TransactionRepository, to_line
from lodestar.api.instruments import Prices, Repo
from lodestar.api.positions import Trades
from lodestar.config.models import AppConfig, DiscretionaryCap, SavingsRate
from lodestar.domain.balances import balance_of, net_worth_by_month
from lodestar.domain.money import quantize
from lodestar.domain.net_worth import net_worth_by_month as worth_by_month
from lodestar.domain.positions import Held, Quote
from lodestar.domain.stats import (
    RATE,
    YEAR,
    month_summary,
    months_back,
    savings_rate_by_month,
    spending_by_category,
    trip_totals,
)

router = APIRouter(prefix="/api/overview", tags=["overview"])

MONTH = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")


class MonthSummaryOut(BaseModel):
    month: str  # YYYY-MM
    income: Decimal
    expenses: Decimal
    saved: Decimal
    savings_rate: Decimal | None  # a fraction: 0.48 is 48%
    savings_rate_12m: Decimal | None
    discretionary: Decimal
    cap: Decimal | None


class CategorySpendingOut(BaseModel):
    category: str
    spent: Decimal


class CategoriesOut(BaseModel):
    period: Literal["month", "year"]
    start: dt.date
    end: dt.date  # inclusive
    categories: list[CategorySpendingOut]  # largest first


class TripTotalOut(BaseModel):
    tag: str
    spent: Decimal
    first_day: dt.date
    last_day: dt.date


class MonthRateOut(BaseModel):
    month: str  # YYYY-MM
    rate: Decimal | None  # (income − expenses) ÷ income; None without income
    below: bool  # under the savings_rate target


class SavingsRateOut(BaseModel):
    target: Decimal | None  # the savings_rate rule's min; None without the rule
    months: list[MonthRateOut]  # from the first ledger month to the chosen one


class BucketWorthOut(BaseModel):
    bucket: str
    value: Decimal  # the bucket's positions at the month end
    at_cost: bool  # some position had no price yet: valued at its purchase price


class NetWorthPointOut(BaseModel):
    month: str  # YYYY-MM; the values are at the month's end
    cash: Decimal  # every account's balance (cash net worth)
    positions: list[BucketWorthOut]  # by bucket; only buckets holding something


class AccountBalanceOut(BaseModel):
    account: str
    balance: Decimal


class BalancesOut(BaseModel):
    date: dt.date  # the chosen month's last day
    accounts: list[AccountBalanceOut]  # every configured account, in config order
    total: Decimal


def get_config(request: Request) -> AppConfig:
    config: AppConfig = request.app.state.config
    return config


def get_ledger(request: Request) -> TransactionRepository:
    return TransactionRepository(request.app.state.engine)


def _cap(config: AppConfig) -> Decimal | None:
    rule = next((r for r in config.rules if isinstance(r, DiscretionaryCap)), None)
    return quantize(rule.limit) if rule else None


def uncounted_categories(config: AppConfig) -> set[str]:
    return {c.name for c in config.categories if not c.stats}


def _first_day(config: AppConfig, month: str | None) -> dt.date:
    """The first day of the month (YYYY-MM; default: this month in the app's timezone)."""
    if month:
        year, number = (int(part) for part in month.split("-"))
        return dt.date(year, number, 1)
    return dt.datetime.now(ZoneInfo(config.settings.timezone)).date().replace(day=1)


MonthParam = Annotated[str | None, Query(pattern=MONTH.pattern)]


@router.get("/month")
def month(
    config: Annotated[AppConfig, Depends(get_config)],
    ledger: Annotated[TransactionRepository, Depends(get_ledger)],
    month: MonthParam = None,
) -> MonthSummaryOut:
    """The chosen month (YYYY-MM; default: this month in the app's timezone)."""
    first = _first_day(config, month)
    since = months_back(first, YEAR - 1)
    until = months_back(first, -1) - dt.timedelta(days=1)
    lines = [to_line(r) for r in ledger.all_matching(Filters(date_from=since, date_to=until))]
    discretionary = {c.name for c in config.categories if c.discretionary}
    s = month_summary(lines, first, discretionary, _cap(config), uncounted_categories(config))
    return MonthSummaryOut(
        month=first.strftime("%Y-%m"),
        income=s.income,
        expenses=s.expenses,
        saved=s.saved,
        savings_rate=s.savings_rate,
        savings_rate_12m=s.savings_rate_12m,
        discretionary=s.discretionary,
        cap=s.cap,
    )


@router.get("/categories")
def categories(
    config: Annotated[AppConfig, Depends(get_config)],
    ledger: Annotated[TransactionRepository, Depends(get_ledger)],
    month: MonthParam = None,
    period: Literal["month", "year"] = "month",
) -> CategoriesOut:
    """Spending by category in the chosen month, or in the calendar year that contains it."""
    first = _first_day(config, month)
    if period == "year":
        start, end = first.replace(month=1), dt.date(first.year + 1, 1, 1)
    else:
        start, end = first, months_back(first, -1)
    last = end - dt.timedelta(days=1)
    lines = [to_line(r) for r in ledger.all_matching(Filters(date_from=start, date_to=last))]
    spent = spending_by_category(lines, start, end, uncounted_categories(config))
    return CategoriesOut(
        period=period,
        start=start,
        end=last,
        categories=[CategorySpendingOut(category=c.category, spent=c.spent) for c in spent],
    )


@router.get("/trips")
def trips(
    config: Annotated[AppConfig, Depends(get_config)],
    ledger: Annotated[TransactionRepository, Depends(get_ledger)],
) -> list[TripTotalOut]:
    """Every trip ever (tags starting with "Vacanza"), newest first."""
    lines = [to_line(r) for r in ledger.all_matching(Filters())]
    return [
        TripTotalOut(tag=t.tag, spent=t.spent, first_day=t.first_day, last_day=t.last_day)
        for t in trip_totals(lines, uncounted_categories(config))
    ]


@router.get("/balances")
def balances(
    config: Annotated[AppConfig, Depends(get_config)],
    ledger: Annotated[TransactionRepository, Depends(get_ledger)],
    month: MonthParam = None,
) -> BalancesOut:
    """Every account's balance at the chosen month's end, as Movimenti computes it."""
    last = months_back(_first_day(config, month), -1) - dt.timedelta(days=1)
    accounts = [
        AccountBalanceOut(account=a.name, balance=balance_of(ledger.totals(a.name, last)))
        for a in config.accounts
    ]
    total = quantize(sum((a.balance for a in accounts), Decimal(0)))
    return BalancesOut(date=last, accounts=accounts, total=total)


@router.get("/net-worth")
def net_worth(
    config: Annotated[AppConfig, Depends(get_config)],
    ledger: Annotated[TransactionRepository, Depends(get_ledger)],
    instruments: Repo,
    trades: Trades,
    prices: Prices,
    month: MonthParam = None,
) -> list[NetWorthPointOut]:
    """Net worth at each month end, from the first ledger month to the chosen one: the cash,
    and the positions held then by bucket, at the newest price on or before the month end."""
    first = _first_day(config, month)
    until = months_back(first, -1) - dt.timedelta(days=1)
    lines = [to_line(r) for r in ledger.all_matching(Filters(date_to=until))]
    held = {i.id: Held(i.spec.name, i.spec.asset_class, i.spec.bucket) for i in instruments.all()}
    history = {
        instrument_id: [Quote(p.date, p.price) for p in stored]
        for instrument_id, stored in prices.history(until).items()
    }
    points = worth_by_month(net_worth_by_month(lines, first), trades.all(), held, history)
    return [
        NetWorthPointOut(
            month=p.month.strftime("%Y-%m"),
            cash=p.cash,
            positions=[
                BucketWorthOut(bucket=b.bucket, value=b.value, at_cost=b.at_cost)
                for b in p.positions
            ],
        )
        for p in points
    ]


@router.get("/savings-rate")
def savings_rate(
    config: Annotated[AppConfig, Depends(get_config)],
    ledger: Annotated[TransactionRepository, Depends(get_ledger)],
    month: MonthParam = None,
) -> SavingsRateOut:
    """The savings rate of each month up to the chosen one, against the plan's target (#116)."""
    first = _first_day(config, month)
    until = months_back(first, -1) - dt.timedelta(days=1)
    lines = [to_line(r) for r in ledger.all_matching(Filters(date_to=until))]
    rule = next((r for r in config.rules if isinstance(r, SavingsRate)), None)
    target = rule.min.quantize(RATE) if rule else None
    return SavingsRateOut(
        target=target,
        months=[
            MonthRateOut(
                month=day.strftime("%Y-%m"),
                rate=rate,
                below=target is not None and rate is not None and rate < target,
            )
            for day, rate in savings_rate_by_month(lines, first, uncounted_categories(config))
        ],
    )
