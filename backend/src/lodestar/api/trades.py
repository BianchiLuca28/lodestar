"""Portafoglio's trades: the log, a preview of the lines a trade writes, add and delete
(design §5 `trades`, §8, issue #102). Amounts come from domain/trades.py."""

import datetime as dt
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request, Response, status
from pydantic import BaseModel

from lodestar.adapters.db.trades_repo import StoredTrade, TradeRepository
from lodestar.adapters.db.transactions_repo import Filters, TransactionRepository, to_line
from lodestar.api.instruments import Repo, Today
from lodestar.api.overview import get_config, get_ledger
from lodestar.api.transactions import ERRORS
from lodestar.config.models import AppConfig
from lodestar.domain.errors import Conflict, FieldError
from lodestar.domain.ledger import LineInput
from lodestar.domain.positions import TradeLine
from lodestar.domain.trades import (
    Category,
    TradeCategories,
    TradeLines,
    TradeSpec,
    first_oversold,
    links_to,
    trade_lines,
    trade_value,
    validate_trade,
)

router = APIRouter(prefix="/api/trades", tags=["trades"], responses=ERRORS)

ZERO = Decimal("0.00")
LINK_WINDOW = dt.timedelta(days=7)  # lines this close to the trade's date can be linked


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
    linked_transaction_id: int | None = None  # the cash is already this ledger line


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


class LinkedLineOut(BaseModel):
    id: int
    date: dt.date
    amount: Decimal
    from_account: str | None
    to_account: str | None
    category: str
    subcategory: str | None
    note: str | None


class PreviewOut(BaseModel):
    value: Decimal  # nominal × price ÷ 100 for bonds, units × price for ETFs
    lines: list[LineOut]  # what saving writes; none when linked
    linked: LinkedLineOut | None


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
    owns_lines: bool  # its lines were written by the app (False: imported or linked)
    transaction_id: int | None


def get_trades(request: Request) -> TradeRepository:
    return TradeRepository(request.app.state.engine)


Trades = Annotated[TradeRepository, Depends(get_trades)]
Config = Annotated[AppConfig, Depends(get_config)]
Ledger = Annotated[TransactionRepository, Depends(get_ledger)]


def categories_of(config: AppConfig) -> TradeCategories:
    portfolio = config.settings.portfolio
    return TradeCategories(
        cash=portfolio.trade_cash.category,
        cash_subcategories={str(k): v for k, v in portfolio.trade_cash.subcategories.items()},
        fees=Category(portfolio.trade_fees.category, portfolio.trade_fees.subcategory),
        taxes=Category(portfolio.trade_taxes.category, portfolio.trade_taxes.subcategory),
    )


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
        linked_transaction_id=data.linked_transaction_id,
    )


def _as_line(spec: TradeSpec) -> TradeLine:
    return TradeLine(spec.date, spec.instrument_id, spec.side, spec.quantity, spec.price)


def _checked(
    data: TradeIn, config: AppConfig, repo: Repo, trades: TradeRepository, today: dt.date
) -> tuple[TradeSpec, TradeLines, LinkedLineOut | None]:
    """A valid trade and the lines it would write, or the FieldError of the first bad field."""
    spec = _spec(data, config)
    instrument = next((i for i in repo.all() if i.id == spec.instrument_id), None)
    if instrument is None:
        raise FieldError("error.unknownInstrument", "instrument_id", "no such instrument")
    if spec.account not in {a.name for a in config.accounts}:
        raise FieldError("error.unknownAccount", "account", f"no account {spec.account!r}")
    validate_trade(spec, instrument.spec.asset_class, today)
    existing = trades.all()
    if first_oversold(existing) is None and first_oversold([*existing, _as_line(spec)]):
        raise FieldError(
            "error.sellMoreThanHeld", "quantity", "more than was held on that date, or later sells"
        )
    linked = None
    if spec.linked_transaction_id is not None:
        row = trades.transaction(spec.linked_transaction_id)
        owned = row is not None and row.id in trades.owned_lines()
        if row is None or owned or not links_to(to_line(row), spec):
            raise FieldError(
                "error.invalidLink",
                "linked_transaction_id",
                "the line must leave (buy) or enter (sell) the trade's account",
            )
        assert row.id is not None
        linked = _linked(row.id, to_line(row))
    lines = trade_lines(
        spec, instrument.spec.name, instrument.spec.asset_class, categories_of(config)
    )
    return spec, lines, linked


def _linked(transaction_id: int, line: LineInput) -> LinkedLineOut:
    return LinkedLineOut(
        id=transaction_id,
        date=line.date,
        amount=line.amount,
        from_account=line.from_account,
        to_account=line.to_account,
        category=line.category,
        subcategory=line.subcategory,
        note=line.note,
    )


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
        owns_lines=trade.owns_lines,
        transaction_id=trade.transaction_id,
    )


@router.get("")
def list_trades(trades: Trades) -> list[TradeOut]:
    """Every trade, newest first."""
    return [_out(t) for t in trades.log()]


@router.post("/preview")
def preview_trade(
    data: TradeIn, config: Config, repo: Repo, trades: Trades, today: Today
) -> PreviewOut:
    """The lines saving would write, computed and validated, nothing stored."""
    _, lines, linked = _checked(data, config, repo, trades, today)
    return PreviewOut(value=lines.value, lines=_lines_out(lines), linked=linked)


@router.post("", status_code=status.HTTP_201_CREATED)
def add_trade(data: TradeIn, config: Config, repo: Repo, trades: Trades, today: Today) -> TradeOut:
    """The trade and its lines, in one database transaction."""
    spec, lines, _ = _checked(data, config, repo, trades, today)
    return _out(trades.get(trades.record(spec, lines)))


@router.delete("/{trade_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_trade(trade_id: int, trades: Trades) -> Response:
    """The trade and the lines it wrote; a linked or imported line stays in the ledger."""
    trades.get(trade_id)  # 404 when missing
    if first_oversold(trades.all()) is None and first_oversold(trades.all(excluding=trade_id)):
        raise Conflict("error.tradeNeededBySell", "a later sell needs this buy")
    trades.delete(trade_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/linkable")
def linkable_lines(
    config: Config,
    ledger: Ledger,
    trades: Trades,
    day: Annotated[dt.date, Query(alias="date")],
    side: Literal["buy", "sell"],
    account: str | None = None,
) -> list[LinkedLineOut]:
    """Ledger lines within a week of the trade that could already hold its cash, closest first;
    lines another trade wrote are left out."""
    target = account or config.settings.portfolio.trade_account
    probe = TradeSpec(day, 0, side, Decimal(1), Decimal(1), target)
    rows = ledger.all_matching(Filters(date_from=day - LINK_WINDOW, date_to=day + LINK_WINDOW))
    owned = trades.owned_lines()
    found = [
        _linked(r.id, to_line(r))
        for r in rows
        if r.id is not None and r.id not in owned and links_to(to_line(r), probe)
    ]
    return sorted(found, key=lambda line: (abs((line.date - day).days), -line.amount))
