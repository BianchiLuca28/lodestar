"""Portafoglio's bond calendar: maturities and next coupons (design §8, issue #103)."""

import datetime as dt
from decimal import Decimal

from fastapi import APIRouter
from pydantic import BaseModel

from lodestar.api.instruments import Repo, Today
from lodestar.api.positions import Trades
from lodestar.api.transactions import ERRORS
from lodestar.domain.coupons import Bond, bond_calendar, held_by_account
from lodestar.domain.instruments import BOND

router = APIRouter(prefix="/api/bonds", tags=["bonds"], responses=ERRORS)


class CouponOut(BaseModel):
    date: dt.date
    instrument_id: int
    name: str
    nominal: Decimal
    rate: Decimal  # yearly, for this coupon: 0.0315 is 3.15%
    gross: Decimal
    net: Decimal  # after the instrument's tax


class HoldingOut(BaseModel):
    account: str
    nominal: Decimal


class MaturityOut(BaseModel):
    instrument_id: int
    name: str
    date: dt.date
    days_left: int  # negative once matured
    matured: bool  # still held: its redemption is to record
    holdings: list[HoldingOut]  # by account


class IncompleteOut(BaseModel):
    instrument_id: int
    name: str


class BondCalendarOut(BaseModel):
    coupons: list[CouponOut]  # the next 12 months, by date
    maturities: list[MaturityOut]  # by date
    incomplete: list[IncompleteOut]  # coupon kind not filled in yet
    gross_total: Decimal
    net_total: Decimal


@router.get("/calendar")
def calendar(repo: Repo, trades: Trades, today: Today) -> BondCalendarOut:
    """The held bonds' maturities and their coupons over the next 12 months, gross and net."""
    bonds = [Bond(i.id, i.spec, i.tax_rate) for i in repo.all() if i.spec.asset_class == BOND]
    holdings = held_by_account(t.spec for t in trades.log())
    result = bond_calendar(bonds, holdings, today)
    return BondCalendarOut(
        coupons=[CouponOut(**vars(c)) for c in result.coupons],
        maturities=[
            MaturityOut(
                instrument_id=m.instrument_id,
                name=m.name,
                date=m.date,
                days_left=m.days_left,
                matured=m.matured,
                holdings=[HoldingOut(account=h.account, nominal=h.nominal) for h in m.holdings],
            )
            for m in result.maturities
        ],
        incomplete=[IncompleteOut(**vars(i)) for i in result.incomplete],
        gross_total=result.gross_total,
        net_total=result.net_total,
    )
