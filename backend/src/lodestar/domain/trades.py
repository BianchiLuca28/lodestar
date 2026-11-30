"""A buy or sell and the ledger lines it writes (design §5 `trades`, issue #102).

The cash line moves the trade's value plus accrued interest: out of the account for a buy,
into it for a sell. It is excluded from stats, since buying an ETF is not spending. Fees
(commissions, stamp duty) and the taxes withheld on a sale are separate expense lines that
count as spending. The trade owns these lines: they change only through it (ADR 0023).
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from lodestar.domain.errors import FieldError
from lodestar.domain.instruments import AssetClass
from lodestar.domain.ledger import LineInput
from lodestar.domain.money import quantize
from lodestar.domain.positions import BOND, TradeLine, worth
from lodestar.domain.prices import STEP

ZERO = Decimal("0.00")
DIFFERENCE_NOTE = "Differenza tra la riga importata e le sue operazioni"


@dataclass(frozen=True)
class TradeSpec:
    date: date
    instrument_id: int
    side: str  # buy · sell
    quantity: Decimal  # bonds: nominal; ETFs: units
    price: Decimal  # bonds: % of nominal; ETFs: € per unit
    account: str
    accrued_interest: Decimal = ZERO  # bonds only: paid on a buy, received on a sale
    fees: Decimal = ZERO  # commissions and stamp duty
    taxes: Decimal = ZERO  # sells only: withheld by the broker


@dataclass(frozen=True)
class Category:
    category: str
    subcategory: str | None


@dataclass(frozen=True)
class TradeCategories:
    cash: str  # the cash line's category
    cash_subcategories: dict[str, str]  # by asset class; none when the class isn't listed
    fees: Category
    taxes: Category


@dataclass(frozen=True)
class TradeLines:
    value: Decimal  # nominal × price ÷ 100 for bonds, units × price for ETFs
    cash: LineInput
    fees: LineInput | None
    taxes: LineInput | None

    def all(self) -> list[LineInput]:
        return [line for line in (self.cash, self.fees, self.taxes) if line is not None]


def trade_value(quantity: Decimal, price: Decimal, asset_class: str) -> Decimal:
    return quantize(worth(quantity, price, asset_class))


def _money(value: Decimal, field: str) -> None:
    if value < 0 or value != quantize(value):
        raise FieldError("error.invalidAmount", field, f"{field}: euros, 2 decimals at most")


def validate_trade(spec: TradeSpec, asset_class: AssetClass, today: date) -> None:
    """Raise FieldError for the first invalid field, in form order. Whether a sell exceeds
    what is held is `first_oversold`'s job: it needs every trade of the instrument."""
    if spec.date > today:
        raise FieldError("error.futureDate", "date", "a trade can't be in the future")
    if spec.side not in ("buy", "sell"):
        raise FieldError("error.invalidSide", "side", "buy or sell")
    if spec.quantity <= 0 or spec.quantity != spec.quantity.quantize(STEP):
        raise FieldError("error.invalidQuantity", "quantity", "positive, 4 decimals at most")
    if spec.price <= 0 or spec.price != spec.price.quantize(STEP):
        raise FieldError("error.invalidPrice", "price", "positive, 4 decimals at most")
    _money(spec.accrued_interest, "accrued_interest")
    if spec.accrued_interest and asset_class != BOND:
        raise FieldError("error.accruedBondsOnly", "accrued_interest", "only bonds accrue")
    _money(spec.fees, "fees")
    _money(spec.taxes, "taxes")
    if spec.taxes and spec.side != "sell":
        raise FieldError("error.taxesSellsOnly", "taxes", "taxes are withheld on a sale")


def _expense(spec: TradeSpec, amount: Decimal, category: Category, note: str) -> LineInput:
    return LineInput(
        date=spec.date,
        amount=amount,
        from_account=spec.account,
        to_account=None,
        category=category.category,
        subcategory=category.subcategory,
        note=note,
        tag=None,
        exclude_from_stats=False,
    )


def trade_lines(
    spec: TradeSpec, name: str, asset_class: str, categories: TradeCategories
) -> TradeLines:
    """The lines a valid trade writes, amounts computed here, never typed."""
    value = trade_value(spec.quantity, spec.price, asset_class)
    buy = spec.side == "buy"
    cash = LineInput(
        date=spec.date,
        amount=value + spec.accrued_interest,
        from_account=spec.account if buy else None,
        to_account=None if buy else spec.account,
        category=categories.cash,
        subcategory=categories.cash_subcategories.get(asset_class),
        note=f"{'Acquisto' if buy else 'Vendita'} {name}",
        tag=None,
        exclude_from_stats=True,
    )
    fees = _expense(spec, spec.fees, categories.fees, f"Commissioni {name}") if spec.fees else None
    taxes = _expense(spec, spec.taxes, categories.taxes, f"Imposte {name}") if spec.taxes else None
    return TradeLines(value, cash, fees, taxes)


def _effect(line: LineInput, account: str) -> Decimal:
    """How a line moves one account's balance."""
    if line.to_account == account:
        return line.amount
    if line.from_account == account:
        return -line.amount
    return Decimal(0)


def difference_line(
    replaced: LineInput, account: str, owned: Sequence[TradeLines], category: str
) -> LineInput | None:
    """When one ledger line held the money of some trades (the Sheet's import), their own lines
    replace it. What it held beyond them (fees folded in, rounding) becomes this line, so the
    account's balance doesn't move; None when they match. A transfer can't be replaced: it
    moves another account too."""
    if replaced.from_account is not None and replaced.to_account is not None:
        raise ValueError("a transfer holds no trade's money alone")
    gap = _effect(replaced, account) - sum(
        (_effect(line, account) for lines in owned for line in lines.all()), Decimal(0)
    )
    if gap == 0:
        return None
    return LineInput(
        date=replaced.date,
        amount=abs(gap),
        from_account=account if gap < 0 else None,
        to_account=account if gap > 0 else None,
        category=category,
        subcategory=None,
        note=DIFFERENCE_NOTE,
        tag=None,
        exclude_from_stats=True,
    )


def first_oversold(trades: Iterable[TradeLine]) -> TradeLine | None:
    """The first sell that sells more than was held at that point, if any. Trades count in
    date order, buys before sells on the same day."""
    held: dict[int, Decimal] = {}
    for trade in sorted(trades, key=lambda t: (t.date, t.side != "buy")):
        quantity = held.get(trade.instrument_id, Decimal(0))
        if trade.side == "sell" and trade.quantity > quantity:
            return trade
        held[trade.instrument_id] = quantity + (
            trade.quantity if trade.side == "buy" else -trade.quantity
        )
    return None
