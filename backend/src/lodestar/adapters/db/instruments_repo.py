"""Instruments in SQLite (design §5 `instruments`, issue #97)."""

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal
from typing import cast

from sqlalchemy import Engine
from sqlmodel import Session, col, select

from lodestar.adapters.db.tables import Instrument
from lodestar.domain.errors import Conflict, NotFound
from lodestar.domain.instruments import (
    AssetClass,
    CouponKind,
    CouponStep,
    InstrumentSpec,
    PriceProvider,
    tax_rate_of,
)


@dataclass(frozen=True)
class StoredInstrument:
    id: int
    spec: InstrumentSpec
    tax_rate: Decimal


def _steps(text: str | None) -> tuple[CouponStep, ...]:
    """'2026-11-15:0.02,2029-11-15:0.03' as steps; the order they were written in."""
    if not text:
        return ()
    pairs = (item.split(":") for item in text.split(","))
    return tuple(CouponStep(dt.date.fromisoformat(day), Decimal(rate)) for day, rate in pairs)


def _stored(row: Instrument) -> StoredInstrument:
    assert row.id is not None
    spec = InstrumentSpec(
        ticker=row.ticker,
        isin=row.isin,
        name=row.name,
        asset_class=cast(AssetClass, row.asset_class),
        bucket=row.bucket,
        price_provider=cast(PriceProvider, row.price_provider or "manual"),
        price_symbol=row.price_symbol,
        maturity=row.maturity,
        coupon_kind=cast(CouponKind | None, row.coupon_kind),
        coupon_rate=Decimal(row.coupon_rate) if row.coupon_rate else None,
        coupon_dates=tuple(row.coupon_dates.split(",")) if row.coupon_dates else (),
        coupon_steps=_steps(row.coupon_steps),
    )
    return StoredInstrument(row.id, spec, Decimal(row.tax_rate))


def _write(row: Instrument, spec: InstrumentSpec) -> None:
    """Copies the editable fields; the ISIN, asset class and tax rate are set once, on add."""
    row.ticker = spec.ticker
    row.name = spec.name
    row.bucket = spec.bucket
    row.price_provider = spec.price_provider
    row.price_symbol = spec.price_symbol
    row.maturity = spec.maturity
    row.coupon_kind = spec.coupon_kind
    row.coupon_rate = str(spec.coupon_rate) if spec.coupon_rate is not None else None
    row.coupon_dates = ",".join(spec.coupon_dates) or None
    steps = (f"{step.start.isoformat()}:{step.rate}" for step in spec.coupon_steps)
    row.coupon_steps = ",".join(steps) or None


class InstrumentRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def all(self) -> list[StoredInstrument]:
        """Every instrument, by name."""
        with Session(self._engine) as session:
            rows = session.exec(select(Instrument).order_by(col(Instrument.name))).all()
            return [_stored(row) for row in rows]

    def get(self, instrument_id: int) -> StoredInstrument:
        with Session(self._engine) as session:
            row = session.get(Instrument, instrument_id)
            if row is None:
                raise NotFound(f"instrument {instrument_id} not found")
            return _stored(row)

    def add(self, spec: InstrumentSpec) -> StoredInstrument:
        """Adds a validated instrument; an ISIN already in use is a Conflict."""
        with Session(self._engine) as session:
            taken = session.exec(select(Instrument).where(Instrument.isin == spec.isin)).first()
            if taken is not None:
                raise Conflict("error.duplicateIsin", f"ISIN {spec.isin} already exists")
            row = Instrument(
                isin=spec.isin,
                name=spec.name,
                asset_class=spec.asset_class,
                tax_rate=str(tax_rate_of(spec.asset_class)),
                bucket=spec.bucket,
            )
            _write(row, spec)
            session.add(row)
            session.commit()
            session.refresh(row)
            return _stored(row)

    def update(self, instrument_id: int, spec: InstrumentSpec) -> StoredInstrument:
        with Session(self._engine) as session:
            row = session.get(Instrument, instrument_id)
            if row is None:
                raise NotFound(f"instrument {instrument_id} not found")
            _write(row, spec)
            session.add(row)
            session.commit()
            session.refresh(row)
            return _stored(row)
