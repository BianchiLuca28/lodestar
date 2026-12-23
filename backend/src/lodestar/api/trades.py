"""Portafoglio's trades: the log, a preview of the lines a trade writes, add, edit and delete
(design §5 `trades`, §8, issues #102 and #122). A trade owns its ledger lines (ADR 0023): they
change only here. Amounts come from domain/trades.py."""

import datetime as dt
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Request, Response, status
from pydantic import BaseModel

from lodestar.adapters.db.idempotency_repo import once
from lodestar.adapters.db.trades_repo import StoredTrade, TradeRepository
from lodestar.api.instruments import Repo, Today
from lodestar.api.overview import get_config
from lodestar.api.transactions import ERRORS
from lodestar.config.catalog import trade_categories_of
from lodestar.config.models import AppConfig
from lodestar.domain.errors import Conflict, FieldError
from lodestar.domain.ledger import LineInput
from lodestar.domain.positions import TradeLine
from lodestar.domain.trades import (
    TradeLines,
    TradeSpec,
    first_oversold,
    trade_lines,
    trade_value,
    validate_trade,
)

router = APIRouter(prefix="/api/trades", tags=["trades"], responses=ERRORS)

ZERO = Decimal("0.00")


class TradeIn(BaseModel):
    date: dt.date
    instrument_id: int
    side: Literal["buy", "sell"]
    quantity: Decimal  # bonds: nominal; ETFs: units
    price: Decimal  # bonds: % of nominal; ETFs: € per unit
    account: str | None = None  # default: settings → portfolio.trade_account
    accrued_interest: Decimal = ZERO  # bonds only
    fees: Decimal = ZERO
    taxes: Decimal = ZERO  # sells only


class LineOut(BaseModel):
    kind: Literal["cash", "fees", "taxes"]
    date: dt.date
    amount: Decimal
    from_account: str | None
    to_account: str | None
    category: str
    subcategory: str | None
    note: str | None
    exclude_from_stats: bool


class PreviewOut(BaseModel):
    value: Decimal  # nominal × price ÷ 100 for bonds, units × price for ETFs
    lines: list[LineOut]  # what saving writes (for an edit: in place of the trade's lines)


class TradeOut(BaseModel):
    id: int
    date: dt.date
    instrument_id: int
    name: str
    asset_class: str
    side: Literal["buy", "sell"]
    quantity: Decimal
    price: Decimal
    value: Decimal
    accrued_interest: Decimal
    fees: Decimal
    taxes: Decimal
    account: str


def get_trades(request: Request) -> TradeRepository:
    return TradeRepository(request.app.state.engine)


Trades = Annotated[TradeRepository, Depends(get_trades)]
Config = Annotated[AppConfig, Depends(get_config)]


def _spec(data: TradeIn, config: AppConfig) -> TradeSpec:
    return TradeSpec(
        date=data.date,
        instrument_id=data.instrument_id,
        side=data.side,
        quantity=data.quantity,
        price=data.price,
        account=data.account or config.settings.portfolio.trade_account,
        accrued_interest=data.accrued_interest,
        fees=data.fees,
        taxes=data.taxes,
    )


def _as_line(spec: TradeSpec) -> TradeLine:
    return TradeLine(spec.date, spec.instrument_id, spec.side, spec.quantity, spec.price)


def _checked(
    data: TradeIn,
    config: AppConfig,
    repo: Repo,
    trades: TradeRepository,
    today: dt.date,
    replacing: int | None = None,
) -> tuple[TradeSpec, TradeLines]:
    """A valid trade and the lines it would write, or the FieldError of the first bad field.
    `replacing`: the trade being edited, left out of the holdings check."""
    spec = _spec(data, config)
    instrument = next((i for i in repo.all() if i.id == spec.instrument_id), None)
    if instrument is None:
        raise FieldError("error.unknownInstrument", "instrument_id", "no such instrument")
    if spec.account not in {a.name for a in config.accounts}:
        raise FieldError("error.unknownAccount", "account", f"no account {spec.account!r}")
    validate_trade(spec, instrument.spec.asset_class, today)
    others = trades.all(excluding=replacing)
    if first_oversold(trades.all()) is None and first_oversold([*others, _as_line(spec)]):
        raise FieldError(
            "error.sellMoreThanHeld", "quantity", "more than was held on that date, or later sells"
        )
    lines = trade_lines(
        spec, instrument.spec.name, instrument.spec.asset_class, trade_categories_of(config)
    )
    return spec, lines


def _lines_out(lines: TradeLines) -> list[LineOut]:
    named: list[tuple[Literal["cash", "fees", "taxes"], LineInput | None]] = [
        ("cash", lines.cash),
        ("fees", lines.fees),
        ("taxes", lines.taxes),
    ]
    return [
        LineOut(
            kind=kind,
            date=line.date,
            amount=line.amount,
            from_account=line.from_account,
            to_account=line.to_account,
            category=line.category,
            subcategory=line.subcategory,
            note=line.note,
            exclude_from_stats=line.exclude_from_stats,
        )
        for kind, line in named
        if line is not None
    ]


def _out(trade: StoredTrade) -> TradeOut:
    s = trade.spec
    return TradeOut(
        id=trade.id,
        date=s.date,
        instrument_id=s.instrument_id,
        name=trade.name,
        asset_class=trade.asset_class,
        side="buy" if s.side == "buy" else "sell",
        quantity=s.quantity,
        price=s.price,
        value=trade_value(s.quantity, s.price, trade.asset_class),
        accrued_interest=s.accrued_interest,
        fees=s.fees,
        taxes=s.taxes,
        account=s.account,
    )


@router.get("")
def list_trades(trades: Trades) -> list[TradeOut]:
    """Every trade, newest first."""
    return [_out(t) for t in trades.log()]


@router.post("/preview")
def preview_trade(
    data: TradeIn,
    config: Config,
    repo: Repo,
    trades: Trades,
    today: Today,
    replacing: int | None = None,
) -> PreviewOut:
    """The lines saving would write, computed and validated, nothing stored. `replacing`: the
    trade being edited."""
    if replacing is not None:
        trades.get(replacing)  # 404 when missing
    _, lines = _checked(data, config, repo, trades, today, replacing)
    return PreviewOut(value=lines.value, lines=_lines_out(lines))


@router.post("", status_code=status.HTTP_201_CREATED)
def add_trade(
    data: TradeIn,
    config: Config,
    repo: Repo,
    trades: Trades,
    today: Today,
    request: Request,
    draft_id: int | None = None,
    idempotency_key: Annotated[str | None, Header()] = None,
) -> TradeOut:
    """The trade and its lines, in one database transaction. `draft_id`: the trade proposal
    from a bank import this records, approved with it (#139). `Idempotency-Key`: the form's
    key; sent again (a retry), the first answer and no second trade (#261)."""

    def save() -> TradeOut:
        spec, lines = _checked(data, config, repo, trades, today)
        return _out(trades.get(trades.record(spec, lines, draft_id)))

    return once(request.app.state.engine, "trades", idempotency_key, TradeOut, save)


@router.put("/{trade_id}")
def edit_trade(
    trade_id: int, data: TradeIn, config: Config, repo: Repo, trades: Trades, today: Today
) -> TradeOut:
    """The trade changed and its lines rewritten, in one database transaction."""
    trades.get(trade_id)  # 404 when missing
    spec, lines = _checked(data, config, repo, trades, today, replacing=trade_id)
    trades.update(trade_id, spec, lines)
    return _out(trades.get(trade_id))


@router.delete("/{trade_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_trade(trade_id: int, trades: Trades) -> Response:
    """The trade and its lines."""
    trades.get(trade_id)  # 404 when missing
    if first_oversold(trades.all()) is None and first_oversold(trades.all(excluding=trade_id)):
        raise Conflict("error.tradeNeededBySell", "a later sell needs this buy")
    trades.delete(trade_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
