"""Portafoglio's instruments: list, add, edit (design §5 `instruments`, §8, issue #97)."""

import datetime as dt
from dataclasses import asdict, replace
from decimal import Decimal
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, ConfigDict

from lodestar.adapters.db.instruments_repo import InstrumentRepository, StoredInstrument
from lodestar.adapters.db.prices_repo import PriceRepository, StoredPrice
from lodestar.api.transactions import ERRORS
from lodestar.config.models import AppConfig
from lodestar.domain.instruments import (
    AssetClass,
    InstrumentSpec,
    PriceProvider,
    validate_instrument,
)
from lodestar.domain.prices import MANUAL, is_stale, validate_manual_price

router = APIRouter(prefix="/api/instruments", tags=["instruments"], responses=ERRORS)


class InstrumentIn(BaseModel):
    ticker: str | None = None
    isin: str
    name: str
    asset_class: AssetClass
    bucket: str
    price_provider: PriceProvider = "manual"
    price_symbol: str | None = None  # yfinance only, e.g. VWCE.DE
    maturity: dt.date | None = None  # bonds only
    coupon_rate: Decimal | None = None  # bonds only; a yearly fraction: 0.025 is 2.5%
    coupon_dates: list[str] = []  # bonds only; "MM-DD"


class InstrumentPatch(BaseModel):
    """The editable fields; the ISIN and asset class are fixed once the instrument exists."""

    model_config = ConfigDict(extra="forbid")

    ticker: str | None = None
    name: str | None = None
    bucket: str | None = None
    price_provider: PriceProvider | None = None
    price_symbol: str | None = None
    maturity: dt.date | None = None
    coupon_rate: Decimal | None = None
    coupon_dates: list[str] | None = None


class PriceOut(BaseModel):
    date: dt.date
    price: Decimal  # ETFs: € per unit; bonds: % of nominal
    source: str  # yfinance · tradegate · borsa_italiana · manual


class PriceIn(BaseModel):
    date: dt.date
    price: Decimal


class InstrumentOut(InstrumentIn):
    id: int
    tax_rate: Decimal  # from the asset class: 0.125 for government bonds, 0.26 for ETFs
    last_price: PriceOut | None = None
    stale: bool = False  # the last price is over a week old


def get_repo(request: Request) -> InstrumentRepository:
    return InstrumentRepository(request.app.state.engine)


def get_buckets(request: Request) -> set[str]:
    config: AppConfig = request.app.state.config
    return {b.id for b in config.buckets}


def get_prices(request: Request) -> PriceRepository:
    return PriceRepository(request.app.state.engine)


def get_today(request: Request) -> dt.date:
    config: AppConfig = request.app.state.config
    return dt.datetime.now(ZoneInfo(config.settings.timezone)).date()


Repo = Annotated[InstrumentRepository, Depends(get_repo)]
Buckets = Annotated[set[str], Depends(get_buckets)]
Prices = Annotated[PriceRepository, Depends(get_prices)]
Today = Annotated[dt.date, Depends(get_today)]


def _out(
    stored: StoredInstrument, last: StoredPrice | None = None, today: dt.date | None = None
) -> InstrumentOut:
    fields = asdict(stored.spec) | {"coupon_dates": list(stored.spec.coupon_dates)}
    price = PriceOut(date=last.date, price=last.price, source=last.source) if last else None
    stale = last is not None and today is not None and is_stale(last.date, today)
    return InstrumentOut(
        id=stored.id, tax_rate=stored.tax_rate, last_price=price, stale=stale, **fields
    )


def _spec(data: InstrumentIn) -> InstrumentSpec:
    return InstrumentSpec(**(data.model_dump() | {"coupon_dates": tuple(data.coupon_dates)}))


@router.get("")
def list_instruments(repo: Repo, prices: Prices, today: Today) -> list[InstrumentOut]:
    """Every instrument, held or on the watchlist, by name, with its last price."""
    latest = prices.latest()
    return [_out(i, latest.get(i.id), today) for i in repo.all()]


@router.post("", status_code=status.HTTP_201_CREATED)
def add_instrument(data: InstrumentIn, repo: Repo, buckets: Buckets) -> InstrumentOut:
    return _out(repo.add(validate_instrument(_spec(data), buckets)))


@router.patch("/{instrument_id}")
def edit_instrument(
    instrument_id: int,
    patch: InstrumentPatch,
    repo: Repo,
    buckets: Buckets,
    prices: Prices,
    today: Today,
) -> InstrumentOut:
    current = repo.get(instrument_id).spec
    changes = patch.model_dump(exclude_unset=True)
    if "coupon_dates" in changes:
        changes["coupon_dates"] = tuple(changes["coupon_dates"] or ())
    spec = validate_instrument(replace(current, **changes), buckets)
    return _out(repo.update(instrument_id, spec), prices.latest().get(instrument_id), today)


@router.post("/{instrument_id}/prices", status_code=status.HTTP_201_CREATED)
def add_manual_price(
    instrument_id: int, data: PriceIn, repo: Repo, prices: Prices, today: Today
) -> PriceOut:
    """A price typed by the user; it wins over a fetched price for the same day."""
    repo.get(instrument_id)  # 404 when missing
    price = validate_manual_price(data.price, data.date, today)
    prices.save(instrument_id, [(data.date, price)], MANUAL)
    return PriceOut(date=data.date, price=price, source=MANUAL)
