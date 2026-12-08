"""Piano's next P3 order and the instrument policy (issue #166, design §6.3, §8, ADR 0016).

The P3 state (its trades, cash and house date) is built here once and shared with the rules:
the cash from the ledger and the trades, the pick from `domain/p3.py`.
"""

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from lodestar.adapters.db.instruments_repo import InstrumentRepository
from lodestar.adapters.db.prices_repo import PriceRepository
from lodestar.adapters.db.trades_repo import StoredTrade, TradeRepository
from lodestar.adapters.db.transactions_repo import Filters, TransactionRepository, to_line
from lodestar.api.instruments import Prices, Repo, Today
from lodestar.api.overview import get_config, get_ledger
from lodestar.api.positions import Trades
from lodestar.config.models import (
    AppConfig,
    Contributions,
    MaturityReinvestment,
    P3Horizon,
    QuarterlyOrder,
    Surplus,
)
from lodestar.domain import p3
from lodestar.domain.instruments import InstrumentSpec
from lodestar.domain.ledger import LineInput
from lodestar.domain.rules import Status
from lodestar.domain.trades import trade_value

router = APIRouter(prefix="/api/plan", tags=["plan"])

DEFAULT_BUCKET = "P3"
DEFAULT_WITHIN_DAYS = 30


def _rule[T](config: AppConfig, kind: type[T]) -> T | None:
    return next((r for r in config.rules if isinstance(r, kind)), None)


def _cash_of(stored: StoredTrade) -> Decimal:
    spec = stored.spec
    value = trade_value(spec.quantity, spec.price, stored.asset_class) + spec.accrued_interest
    if spec.side == "buy":
        return value + spec.fees
    return value - spec.fees - spec.taxes


@dataclass(frozen=True)
class P3State:
    bucket: str
    trades: list[p3.P3Trade]  # oldest first
    cash: Decimal
    house_date: dt.date | None
    maturities: list[p3.Maturity]
    orders: list[dt.date]  # P3 buys, reinvestments on time left out

    @property
    def last_country(self) -> str | None:
        return p3.last_order_country(self.trades, p3.reinvestment_ids(self.maturities))


def p3_state(
    config: AppConfig,
    lines: list[LineInput],
    log: list[StoredTrade],
    instruments: dict[int, InstrumentSpec],
    today: dt.date,
) -> P3State:
    """P3's trades, cash, maturities and orders from the ledger and the trades."""
    order = _rule(config, QuarterlyOrder)
    bucket = order.bucket if order else DEFAULT_BUCKET
    trades = sorted(
        (
            p3.P3Trade(
                s.id,
                s.spec.date,
                s.spec.side,  # type: ignore[arg-type]
                spec.isin,
                spec.name,
                s.spec.quantity,
                _cash_of(s),
                spec.maturity,
            )  # fmt: skip
            for s in log
            if (spec := instruments.get(s.spec.instrument_id)) is not None
            and spec.bucket == bucket
            and s.spec.date <= today
        ),
        key=lambda t: (t.date, t.id),
    )

    pay = _rule(config, Contributions)
    transfers = (
        [(ln.date, ln.amount) for ln in lines
         if (ln.from_account, ln.to_account) == (pay.transfer.from_, pay.transfer.to)]
        if pay else []
    )  # fmt: skip
    contributions = {b.id: b.monthly_contribution for b in config.buckets}
    total = sum(contributions.values(), Decimal(0))
    share = contributions.get(bucket, Decimal(0)) / total if total else Decimal(0)
    surplus = _rule(config, Surplus)

    def surplus_to_bucket(day: dt.date) -> bool:
        if surplus is None:
            return False
        return any(
            d.bucket == bucket
            and (d.from_ is None or d.from_ <= day)
            and (d.until is None or day <= d.until)
            for d in surplus.destination
        )

    category = config.settings.portfolio.trade_coupons
    coupons = (
        [(ln.date, ln.amount) for ln in lines
         if ln.to_account and not ln.from_account and ln.category == category.category
         and (category.subcategory is None or ln.subcategory == category.subcategory)]
        if category else []
    )  # fmt: skip
    anchor = order.cash_from if order else None
    cash = p3.p3_cash(
        transfers,
        pay.transfer.amount if pay else Decimal(0),
        share,
        surplus_to_bucket,
        coupons,
        trades,
        today,
        p3.Anchor(anchor.date, anchor.amount) if anchor else None,
    )
    within = _rule(config, MaturityReinvestment)
    found = p3.maturities(trades, today, within.within_days if within else DEFAULT_WITHIN_DAYS)
    skip = p3.reinvestment_ids(found)
    orders = [t.date for t in trades if t.side == "buy" and t.id not in skip]
    house = next((b.expected_house_date for b in config.buckets if b.id == bucket), None)
    return P3State(bucket, trades, cash, house, found, orders)


def load_p3_state(
    config: AppConfig,
    ledger: TransactionRepository,
    trades: TradeRepository,
    repo: InstrumentRepository,
    today: dt.date,
) -> P3State:
    lines = [to_line(r) for r in ledger.all_matching(Filters(date_to=today))]
    instruments = {i.id: i.spec for i in repo.all()}
    return p3_state(config, lines, trades.log(), instruments, today)


class BondOut(BaseModel):
    country: str
    name: str
    isin: str
    maturity: dt.date
    lot: Decimal | None


class P3OrderOut(BaseModel):
    date: dt.date
    status: Status  # the quarterly order's
    due: dt.date | None  # the order month's last day
    cash: Decimal  # P3 cash on the broker
    reason: p3.Reason  # first · alternation · reinvestment · switch · none
    bond: BondOut | None  # None: the switch instrument, or no bond in the pair fits
    switch_to: str | None
    price: Decimal  # % of nominal used for the estimate
    price_known: bool  # False: estimated at par
    nominal: Decimal
    cost: Decimal
    remainder: Decimal  # waits for the next quarter


def _prices_by_isin(repo: InstrumentRepository, prices: PriceRepository) -> dict[str, Decimal]:
    latest = prices.latest()
    return {i.spec.isin: latest[i.id].price for i in repo.all() if i.id in latest}


@router.get("/p3-order")
def next_p3_order(
    config: Annotated[AppConfig, Depends(get_config)],
    ledger: Annotated[TransactionRepository, Depends(get_ledger)],
    trades: Trades,
    repo: Repo,
    prices: Prices,
    today: Today,
) -> P3OrderOut:
    """The next quarterly P3 order: when, the cash, which bond and how much (ADR 0016)."""
    state = load_p3_state(config, ledger, trades, repo, today)
    order = _rule(config, QuarterlyOrder)
    status = p3.quarterly_order(today, order.months, state.orders) if order else None
    horizon = _rule(config, P3Horizon)
    switched = bool(
        horizon and state.house_date
        and today >= p3.switch_date(state.house_date, horizon.months_before_house_date)
    )  # fmt: skip
    policy = config.instrument_policy.buckets.get(state.bucket)
    pair = [
        p3.PairItem(i.country, i.name, i.isin, i.maturity, i.lot)
        for i in (policy.alternation_pair or [] if policy else [])
    ]
    by_isin = _prices_by_isin(repo, prices)
    chosen = p3.pick(
        state.cash,
        pair,
        state.house_date or dt.date.max,
        switched,
        state.last_country,
        p3.pending_country(state.maturities),
        by_isin.get,
    )
    item = chosen.item
    return P3OrderOut(
        date=today,
        status=status.status if status else "not_evaluated",
        due=status.dates.get("due") if status else None,
        cash=chosen.cash,
        reason=chosen.reason,
        bond=BondOut(
            country=item.country,
            name=item.name,
            isin=item.isin,
            maturity=item.maturity,
            lot=item.lot,
        )
        if item
        else None,  # fmt: skip
        switch_to=horizon.switch_to if switched and horizon else None,
        price=chosen.price,
        price_known=chosen.price_known,
        nominal=chosen.nominal,
        cost=chosen.cost,
        remainder=chosen.remainder,
    )


class AllowedOut(BaseModel):
    """One allowed entry: a named instrument, or a kind with its conditions."""

    instrument: str | None = None
    kind: str | None = None
    countries: list[str] = []
    coupon: str | None = None
    repayment: str | None = None
    max_price: Decimal | None = None
    mature_by: str | None = None


class BucketPolicyOut(BaseModel):
    bucket: str
    allowed: list[AllowedOut]
    under_review: list[str]
    fallback: str | None


class InstrumentPolicyOut(BaseModel):
    buckets: list[BucketPolicyOut]
    never_buy: list[str]


def _allowed(entry: str | dict[str, Any]) -> AllowedOut:
    if isinstance(entry, str):
        return AllowedOut(instrument=entry)
    known = set(AllowedOut.model_fields) - {"instrument"}
    return AllowedOut(**{k: v for k, v in entry.items() if k in known})


@router.get("/instrument-policy")
def instrument_policy(config: Annotated[AppConfig, Depends(get_config)]) -> InstrumentPolicyOut:
    """instrument_policy.yaml, read-only: what each bucket may buy and the never-buy list."""
    policy = config.instrument_policy
    return InstrumentPolicyOut(
        buckets=[
            BucketPolicyOut(
                bucket=bucket,
                allowed=[_allowed(a) for a in p.allowed],
                under_review=list(p.under_review),
                fallback=p.fallback,
            )
            for bucket, p in policy.buckets.items()
        ],
        never_buy=list(policy.never_buy),
    )
