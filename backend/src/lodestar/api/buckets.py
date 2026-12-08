"""Portafoglio's buckets against their target (design §8, issue #101).

The numbers and statuses come from domain/buckets.py.
"""

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from lodestar.adapters.db.instruments_repo import InstrumentRepository
from lodestar.adapters.db.prices_repo import PriceRepository
from lodestar.adapters.db.trades_repo import TradeRepository
from lodestar.adapters.db.transactions_repo import Filters, TransactionRepository, to_line
from lodestar.api.instruments import Prices, Repo, Today
from lodestar.api.overview import get_config, get_ledger, uncounted_categories
from lodestar.api.positions import Trades, open_positions
from lodestar.config.models import AppConfig, EmergencyFund, Trajectory
from lodestar.domain.balances import balance_of
from lodestar.domain.buckets import (
    Goal,
    MonthsOfSpending,
    Point,
    Range,
    Status,
    TrajectoryLine,
    assess,
    average_monthly_spending,
    cash_by_bucket,
    parse_target,
    shares,
)
from lodestar.domain.money import quantize

router = APIRouter(prefix="/api/buckets", tags=["buckets"])

AVERAGE_OVER_MONTHS = 12  # unless the emergency_fund rule says otherwise


class PointOut(BaseModel):
    date: dt.date
    value: Decimal


class TargetOut(BaseModel):
    kind: Literal["range", "months_of_spending", "goal"]
    min: Decimal | None = None  # range
    max: Decimal | None = None  # range
    aim: Decimal | None = None  # range: the level to keep, if set
    months: int | None = None  # months of spending
    amount: Decimal | None = None  # goal


class BucketOut(BaseModel):
    id: str
    name: str
    cash: Decimal  # balances of the accounts mapped to it
    investments: Decimal  # market value of its positions (at cost while unpriced)
    value: Decimal
    target: TargetOut | None  # None: value only
    status: Status | None  # None: nothing to compare with
    monthly_spending: Decimal | None  # months of spending: the average used
    months_covered: Decimal | None
    needed: Decimal | None  # months of spending: the value that meets the target
    progress: Decimal | None  # goal: value ÷ goal, a fraction
    projected: Decimal | None  # goal: the plan's trajectory today
    warning_below: Decimal | None  # goal: how far under the trajectory is still ok
    next_point: PointOut | None  # goal: the trajectory's next point
    monthly_contribution: Decimal  # the plan's monthly contribution (buckets.yaml)
    share: Decimal | None = None  # of the total, a fraction; None when worth zero or less


class BucketsOut(BaseModel):
    date: dt.date  # today: balances and last prices
    buckets: list[BucketOut]  # in buckets.yaml order


@dataclass(frozen=True)
class BucketWorth:
    """What each bucket holds today, shared by Portafoglio and the rules (#164)."""

    balances: dict[str, Decimal]  # per account
    cash: dict[str, Decimal]  # per bucket
    investments: dict[str, Decimal]
    monthly_spending: Decimal | None  # average over the emergency fund rule's months

    def value(self, bucket: str) -> Decimal:
        zero = Decimal(0)
        return quantize(self.cash.get(bucket, zero) + self.investments.get(bucket, zero))


def bucket_worth(
    config: AppConfig,
    ledger: TransactionRepository,
    trades: TradeRepository,
    repo: InstrumentRepository,
    prices: PriceRepository,
    today: dt.date,
) -> BucketWorth:
    balances = {a.name: balance_of(ledger.totals(a.name, today)) for a in config.accounts}
    cash = cash_by_bucket(balances, {a.name: a.bucket for a in config.accounts})
    investments: dict[str, Decimal] = {}
    for position in open_positions(trades, repo, prices):
        investments[position.bucket] = investments.get(position.bucket, Decimal(0)) + position.value
    fund = next((r for r in config.rules if isinstance(r, EmergencyFund)), None)
    lines = [to_line(r) for r in ledger.all_matching(Filters(date_to=today))]
    spending = average_monthly_spending(
        lines,
        today,
        fund.average_over_months if fund else AVERAGE_OVER_MONTHS,
        uncounted_categories(config),
    )
    return BucketWorth(balances, cash, investments, spending)


def _target(target: Range | MonthsOfSpending | Goal | None) -> TargetOut | None:
    if isinstance(target, Range):
        return TargetOut(kind="range", min=target.min, max=target.max, aim=target.aim)
    if isinstance(target, MonthsOfSpending):
        return TargetOut(kind="months_of_spending", months=target.months)
    if isinstance(target, Goal):
        return TargetOut(kind="goal", amount=target.amount)
    return None


@router.get("")
def list_buckets(
    config: Annotated[AppConfig, Depends(get_config)],
    ledger: Annotated[TransactionRepository, Depends(get_ledger)],
    trades: Trades,
    repo: Repo,
    prices: Prices,
    today: Today,
) -> BucketsOut:
    """Each bucket's value today against its target in buckets.yaml."""
    worth = bucket_worth(config, ledger, trades, repo, prices, today)
    cash, investments, spending = worth.cash, worth.investments, worth.monthly_spending
    trajectories = {r.bucket: r for r in config.rules if isinstance(r, Trajectory) and r.points}

    result = []
    for bucket in config.buckets:
        rule = trajectories.get(bucket.id)
        line = (
            TrajectoryLine(tuple(Point(p.date, p.value) for p in rule.points), rule.warning_below)
            if rule
            else None
        )
        target = parse_target(bucket.target)
        check = assess(
            bucket.id,
            cash.get(bucket.id, Decimal(0)),
            investments.get(bucket.id, Decimal(0)),
            target,
            today,
            monthly_spending=spending,
            trajectory=line,
        )
        result.append(
            BucketOut(
                id=bucket.id,
                name=bucket.name,
                monthly_contribution=quantize(bucket.monthly_contribution),
                cash=check.cash,
                investments=check.investments,
                value=check.value,
                target=_target(target),
                status=check.status,
                monthly_spending=check.monthly_spending,
                months_covered=check.months_covered,
                needed=check.needed,
                progress=check.progress,
                projected=check.projected,
                warning_below=rule.warning_below if rule and isinstance(target, Goal) else None,
                next_point=(
                    PointOut(date=check.next_point.date, value=check.next_point.value)
                    if check.next_point
                    else None
                ),
            )
        )
    split = shares({b.id: b.value for b in result})
    return BucketsOut(
        date=today, buckets=[b.model_copy(update={"share": split[b.id]}) for b in result]
    )
