"""Portafoglio's instruments: list, add, edit (design §5 `instruments`, §8, issue #97)."""

import datetime as dt
from dataclasses import asdict, replace
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, ConfigDict

from lodestar.adapters.db.instruments_repo import InstrumentRepository, StoredInstrument
from lodestar.api.transactions import ERRORS
from lodestar.config.models import AppConfig
from lodestar.domain.instruments import (
    AssetClass,
    InstrumentSpec,
    PriceProvider,
    validate_instrument,
)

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


class InstrumentOut(InstrumentIn):
    id: int
    tax_rate: Decimal  # from the asset class: 0.125 for government bonds, 0.26 for ETFs


def get_repo(request: Request) -> InstrumentRepository:
    return InstrumentRepository(request.app.state.engine)


def get_buckets(request: Request) -> set[str]:
    config: AppConfig = request.app.state.config
    return {b.id for b in config.buckets}


Repo = Annotated[InstrumentRepository, Depends(get_repo)]
Buckets = Annotated[set[str], Depends(get_buckets)]


def _out(stored: StoredInstrument) -> InstrumentOut:
    fields = asdict(stored.spec) | {"coupon_dates": list(stored.spec.coupon_dates)}
    return InstrumentOut(id=stored.id, tax_rate=stored.tax_rate, **fields)


def _spec(data: InstrumentIn) -> InstrumentSpec:
    return InstrumentSpec(**(data.model_dump() | {"coupon_dates": tuple(data.coupon_dates)}))


@router.get("")
def list_instruments(repo: Repo) -> list[InstrumentOut]:
    """Every instrument, held or on the watchlist, by name."""
    return [_out(i) for i in repo.all()]


@router.post("", status_code=status.HTTP_201_CREATED)
def add_instrument(data: InstrumentIn, repo: Repo, buckets: Buckets) -> InstrumentOut:
    return _out(repo.add(validate_instrument(_spec(data), buckets)))


@router.patch("/{instrument_id}")
def edit_instrument(
    instrument_id: int, patch: InstrumentPatch, repo: Repo, buckets: Buckets
) -> InstrumentOut:
    current = repo.get(instrument_id).spec
    changes = patch.model_dump(exclude_unset=True)
    if "coupon_dates" in changes:
        changes["coupon_dates"] = tuple(changes["coupon_dates"] or ())
    spec = validate_instrument(replace(current, **changes), buckets)
    return _out(repo.update(instrument_id, spec))
