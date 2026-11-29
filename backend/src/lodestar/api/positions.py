"""Portafoglio's positions: what is held, its value and P/L (design §8, issue #100)."""

import datetime as dt
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from lodestar.adapters.db.instruments_repo import InstrumentRepository
from lodestar.adapters.db.prices_repo import PriceRepository
from lodestar.adapters.db.trades_repo import TradeRepository
from lodestar.api.instruments import Prices, Repo, Today
from lodestar.api.transactions import ERRORS
from lodestar.domain.instruments import AssetClass
from lodestar.domain.positions import (
    Held,
    Position,
    Quote,
    Totals,
    bucket_totals,
    positions,
    totals,
)
from lodestar.domain.prices import is_stale

router = APIRouter(prefix="/api/positions", tags=["positions"], responses=ERRORS)


class QuoteOut(BaseModel):
    date: dt.date
    price: Decimal  # ETFs: € per unit; bonds: % of nominal
    stale: bool  # over a week old


class PositionOut(BaseModel):
    instrument_id: int
    name: str
    asset_class: AssetClass
    bucket: str
    quantity: Decimal  # bonds: nominal; ETFs: units
    average_price: Decimal  # same unit as the price; fees excluded
    cost: Decimal
    last_price: QuoteOut | None  # None: no price yet, valued at cost
    value: Decimal
    pnl: Decimal | None
    pnl_pct: Decimal | None  # a fraction: 0.0525 is 5.25%


class TotalsOut(BaseModel):
    cost: Decimal
    value: Decimal
    pnl: Decimal
    pnl_pct: Decimal | None


class BucketTotalsOut(TotalsOut):
    bucket: str


class PositionsOut(BaseModel):
    positions: list[PositionOut]
    buckets: list[BucketTotalsOut]
    total: TotalsOut


def get_trades(request: Request) -> TradeRepository:
    return TradeRepository(request.app.state.engine)


Trades = Annotated[TradeRepository, Depends(get_trades)]


def _totals(t: Totals) -> TotalsOut:
    return TotalsOut(cost=t.cost, value=t.value, pnl=t.pnl, pnl_pct=t.pnl_pct)


def open_positions(
    trades: TradeRepository, repo: InstrumentRepository, prices: PriceRepository
) -> list[Position]:
    """The open positions at their last price (also what buckets are worth, issue #101)."""
    instruments: dict[int, Held] = {
        i.id: Held(i.spec.name, i.spec.asset_class, i.spec.bucket) for i in repo.all()
    }
    quotes = {i: Quote(p.date, p.price) for i, p in prices.latest().items()}
    return positions(trades.all(), instruments, quotes)


@router.get("")
def list_positions(trades: Trades, repo: Repo, prices: Prices, today: Today) -> PositionsOut:
    """Open positions in bucket order, with totals per bucket and overall."""
    held = open_positions(trades, repo, prices)
    return PositionsOut(
        positions=[
            PositionOut(
                instrument_id=p.instrument_id,
                name=p.name,
                asset_class=p.asset_class,
                bucket=p.bucket,
                quantity=p.quantity,
                average_price=p.average_price,
                cost=p.cost,
                last_price=(
                    QuoteOut(
                        date=p.last_price.date,
                        price=p.last_price.price,
                        stale=is_stale(p.last_price.date, today),
                    )
                    if p.last_price
                    else None
                ),
                value=p.value,
                pnl=p.pnl,
                pnl_pct=p.pnl_pct,
            )
            for p in held
        ],
        buckets=[
            BucketTotalsOut(bucket=b.bucket, **_totals(b).model_dump()) for b in bucket_totals(held)
        ],
        total=_totals(totals(held)),
    )
